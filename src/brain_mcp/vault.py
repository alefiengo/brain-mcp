"""Capa de acceso al vault de Obsidian (única fuente de verdad).

Toda ruta recibida se resuelve y valida dentro del root del vault:
el path traversal es un error, no un warning. Las notas mantienen
frontmatter YAML válido (`title`, `created`, `updated`, `tags`).
Los backups de escrituras destructivas viven fuera del vault
(`<cwd>/.brain/backup` por defecto).
"""

import hashlib
import logging
import os
import re
import shutil
import stat
import tempfile
import threading
from dataclasses import dataclass, field
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml

logger = logging.getLogger(__name__)

_FRONTMATTER_RE = re.compile(r"\A---[^\S\r\n]*\r?\n(.*?)\r?\n---[^\S\r\n]*(?:\r?\n|\Z)", re.DOTALL)
_BACKUP_DIRNAME = "backup"


class VaultError(Exception):
    """Error semántico de vault, con mensaje útil para el agente."""


class PathTraversalError(VaultError):
    """La ruta solicitada escapa del vault."""


class NoteNotFoundError(VaultError):
    """La nota no existe en el vault."""


class NoteAlreadyExistsError(VaultError):
    """Ya existe una nota en la ruta indicada."""


def vault_operation(operation):
    """Serializa operaciones de una instancia y traduce fallos de filesystem."""

    @wraps(operation)
    def run(self, *args, **kwargs):
        with self._lock:
            try:
                return operation(self, *args, **kwargs)
            except (OSError, UnicodeError) as exc:
                raise VaultError(f"no se pudo {operation.__name__} en el vault: {exc}") from exc

    return run


@dataclass
class Note:
    """Una nota leída del vault: frontmatter + contenido."""

    path: str  # ruta relativa al root del vault
    frontmatter: dict[str, Any] = field(default_factory=dict)
    content: str = ""
    source: bytes | None = field(default=None, repr=False)

    @property
    def revision(self) -> str:
        """Huella del archivo leído, para detectar cambios antes de escribir."""
        return hashlib.sha256(self.source or b"").hexdigest()

    @property
    def title(self) -> str:
        return str(self.frontmatter.get("title", ""))

    @property
    def tags(self) -> list[str]:
        return _normalize_tags(self.frontmatter.get("tags"))


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def parse_frontmatter(text: str, *, strict: bool = False) -> tuple[dict[str, Any], str]:
    """Separa frontmatter YAML del cuerpo. Si no hay, devuelve ({}, texto)."""
    match = _FRONTMATTER_RE.match(text)
    if not match:
        if strict and text.startswith("---"):
            raise VaultError("frontmatter incompleto: corrige el YAML antes de escribir")
        return {}, text
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        if strict:
            raise VaultError("frontmatter YAML inválido: corrígelo antes de escribir") from exc
        logger.warning("Frontmatter YAML inválido; se trata el texto como cuerpo")
        return {}, text
    if not isinstance(meta, dict):
        if strict and meta is not None:
            raise VaultError("el frontmatter debe ser un mapa YAML")
        meta = {}
    return meta, text[match.end() :]


def dump_frontmatter(meta: dict[str, Any], content: str) -> str:
    """Serializa frontmatter + cuerpo. Garantiza YAML válido."""
    fm = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).strip()
    return f"---\n{fm}\n---\n{content}"


def _normalize_tags(tags: Any) -> list[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        return [t.strip() for t in tags.split(",") if t.strip()]
    if isinstance(tags, (list, tuple)):
        return [str(t) for t in tags]
    raise VaultError("tags debe ser una lista o un string separado por comas")


class Vault:
    """Acceso de archivos sobre el vault. No guarda contenido fuera de él."""

    def __init__(self, root: Path | str, backup_dir: Path | str | None = None):
        self._lock = threading.RLock()
        self.root = Path(root).expanduser().resolve()
        if not self.root.is_dir():
            raise VaultError(f"el vault no es un directorio válido: {self.root}")
        if backup_dir is None:
            backup_dir = Path.cwd() / ".brain"
        self.backup_dir = Path(backup_dir).expanduser().resolve() / _BACKUP_DIRNAME
        if self.backup_dir.is_relative_to(self.root):
            raise VaultError("los backups deben estar fuera del vault")

    # -- rutas ------------------------------------------------------------

    def resolve(self, rel_path: str) -> Path:
        """Resuelve una ruta relativa y valida que quede dentro del vault."""
        candidate = (self.root / rel_path).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            msg = f"ruta fuera del vault (path traversal): {rel_path}"
            raise PathTraversalError(msg)
        return candidate

    def relpath(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    # -- lectura ----------------------------------------------------------

    @vault_operation
    def list_notes(self) -> list[str]:
        """Lista todas las notas `.md` del vault, como rutas relativas."""
        return sorted(
            self.relpath(self.resolve(self.relpath(p)))
            for p in self.root.rglob("*.md")
            if p.is_file()
        )

    @vault_operation
    def read_note(self, rel_path: str) -> Note:
        """Lee una nota y devuelve su frontmatter parseado + contenido."""
        path = self._note_path(rel_path)
        if not path.is_file():
            raise NoteNotFoundError(f"nota no encontrada: {rel_path}")
        try:
            source = path.read_bytes()
        except FileNotFoundError as exc:
            raise NoteNotFoundError(f"nota no encontrada: {rel_path}") from exc
        meta, content = parse_frontmatter(source.decode("utf-8"))
        return Note(path=self.relpath(path), frontmatter=meta, content=content, source=source)

    # -- escritura --------------------------------------------------------

    @vault_operation
    def create_note(
        self,
        rel_path: str,
        content: str,
        *,
        tags: list[str] | None = None,
        title: str | None = None,
    ) -> Note:
        """Crea una nota con frontmatter automático (title, created, tags)."""
        path = self._note_path(rel_path)
        if path.exists():
            raise NoteAlreadyExistsError(f"ya existe una nota en: {rel_path}")
        existing_meta, body = parse_frontmatter(content, strict=True)
        meta = dict(existing_meta)
        meta.setdefault("title", title or path.stem)
        meta.setdefault("created", _now())
        meta["updated"] = _now()
        meta["tags"] = _normalize_tags(existing_meta.get("tags", tags))
        path.parent.mkdir(parents=True, exist_ok=True)
        self._atomic_write(path, dump_frontmatter(meta, body).encode("utf-8"), create=True)
        return self.read_note(rel_path)

    @vault_operation
    def append_to_note(
        self, rel_path: str, text: str, *, expected_revision: str | None = None
    ) -> Note:
        """Agrega texto al final de una nota, preservando el frontmatter."""
        note = self.read_note(rel_path)
        if expected_revision is not None and note.revision != expected_revision:
            raise VaultError("la revisión cambió; vuelve a leer la nota antes de actualizar")
        if not text.endswith("\n"):
            text += "\n"
        self._write(note, note.content + ("\n" if note.content else "") + text)
        return self.read_note(rel_path)

    @vault_operation
    def update_section(
        self, rel_path: str, heading: str, text: str, *, expected_revision: str | None = None
    ) -> Note:
        """Reemplaza el cuerpo de una sección `## <heading>`.

        Si la sección no existe, se agrega al final de la nota. Antes de
        sobrescribir contenido no vacío se guarda un backup fuera del vault.
        """
        note = self.read_note(rel_path)
        if expected_revision is not None and note.revision != expected_revision:
            raise VaultError("la revisión cambió; vuelve a leer la nota antes de actualizar")
        if not heading.strip() or "\n" in heading or "\r" in heading:
            raise VaultError("heading debe ser un título no vacío de una sola línea")
        bounds = _section_bounds(note.content, heading)
        if bounds is not None:
            start, end = bounds
            parse_frontmatter((note.source or b"").decode("utf-8"), strict=True)
            if note.content.strip():
                self._backup(note)
            new_content = (
                note.content[:start] + f"## {heading}\n{text.rstrip()}\n\n" + note.content[end:]
            )
        else:
            new_content = note.content.rstrip() + f"\n\n## {heading}\n{text.rstrip()}\n"
        self._write(note, new_content)
        return self.read_note(rel_path)

    @vault_operation
    def delete_note(self, rel_path: str) -> None:
        """Borra una nota del vault. No borra directorios."""
        path = self._note_path(rel_path)
        if not path.is_file():
            raise NoteNotFoundError(f"nota no encontrada: {rel_path}")
        path.unlink()

    # -- internals --------------------------------------------------------

    def _write(self, note: Note, content: str) -> None:
        """Escribe una nota preservando frontmatter y actualizando `updated`."""
        parse_frontmatter((note.source or b"").decode("utf-8"), strict=True)
        meta = dict(note.frontmatter)
        meta.setdefault("title", Path(note.path).stem)
        meta.setdefault("created", _now())
        meta["updated"] = _now()
        meta["tags"] = _normalize_tags(meta.get("tags"))
        path = self.resolve(note.path)
        self._atomic_write(
            path, dump_frontmatter(meta, content).encode("utf-8"), expected=note.source
        )

    def _backup(self, note: Note) -> None:
        """Backup de contenido no vacío antes de sobrescribirlo."""
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%dT%H%M%S%f")
        dest = self.backup_dir / f"{Path(note.path).stem}.{stamp}.{uuid4().hex}.md"
        fd, name = tempfile.mkstemp(prefix=".backup-", suffix=".tmp", dir=self.backup_dir)
        temporary = Path(name)
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(
                    note.source
                    if note.source is not None
                    else dump_frontmatter(note.frontmatter, note.content).encode("utf-8")
                )
                file.flush()
                os.fsync(file.fileno())
            os.link(temporary, dest)
            _sync_directory(self.backup_dir)
        finally:
            temporary.unlink(missing_ok=True)
        logger.info("backup de %s en %s", note.path, dest)

    def _note_path(self, rel_path: str) -> Path:
        path = self.resolve(rel_path)
        if path.suffix.lower() != ".md":
            raise VaultError(f"la ruta debe ser una nota Markdown (.md): {rel_path}")
        return path

    @vault_operation
    def list_recent(self, limit: int = 10) -> list[str]:
        recent = []
        for rel in self.list_notes():
            try:
                recent.append((self.resolve(rel).stat().st_mtime_ns, rel))
            except FileNotFoundError:
                continue
        return [rel for _, rel in sorted(recent, reverse=True)[: max(0, limit)]]

    def _atomic_write(
        self, path: Path, data: bytes, *, create: bool = False, expected: bytes | None = None
    ) -> None:
        """Publica un archivo completo y rechaza una revisión externa distinta.

        La comparación es optimista: un editor externo no comparte nuestro lock.
        """
        fd, name = tempfile.mkstemp(prefix=".brain-", suffix=".tmp", dir=path.parent)
        temporary = Path(name)
        try:
            with os.fdopen(fd, "wb") as file:
                if not create:
                    os.fchmod(file.fileno(), stat.S_IMODE(path.stat().st_mode))
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            # Revalidar enlaces/rutas también inmediatamente antes de publicar.
            if self.resolve(self.relpath(path)) != path:
                raise PathTraversalError("la ruta cambió durante la escritura")
            if create:
                try:
                    os.link(temporary, path)
                except FileExistsError as exc:
                    raise NoteAlreadyExistsError(
                        f"ya existe una nota en: {self.relpath(path)}"
                    ) from exc
            else:
                if path.read_bytes() != expected:
                    raise VaultError(
                        "la nota cambió durante la actualización; "
                        f"vuelve a leerla: {self.relpath(path)}"
                    )
                os.replace(temporary, path)
            _sync_directory(path.parent)
        finally:
            temporary.unlink(missing_ok=True)


def _sync_directory(path: Path) -> None:
    """Hace durable la publicación en sistemas que soportan fsync de directorios."""
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _section_bounds(content: str, heading: str) -> tuple[int, int] | None:
    start = None
    offset = 0
    fence = None
    for line in content.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            token = marker[1]
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = None
        elif fence is None:
            match = re.match(r"^ {0,3}(#{1,6})[ \t]+(.*)", line)
            if match:
                level = len(match[1])
                title = re.sub(r"[ \t]+#+[ \t]*$", "", match[2].strip())
                if start is not None and level <= 2:
                    return start, offset
                if start is None and level == 2 and title == heading:
                    start = offset
        offset += len(line)
    return (start, len(content)) if start is not None else None


def copy_fixture_vault(fixture_root: Path, dest: Path, backup_dir: Path | None = None) -> Vault:
    """Copia un vault fixture a un directorio temporal (para tests de CRUD)."""
    shutil.copytree(fixture_root, dest, dirs_exist_ok=True)
    return Vault(dest, backup_dir=backup_dir)
