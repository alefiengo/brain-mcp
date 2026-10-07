"""Configuración validada antes de abrir recursos o escribir artefactos."""

import hashlib
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from brain_mcp.vault import VaultError


def default_index_dir() -> Path:
    """Artefactos del modo legado en el cwd, independientes del paquete instalado."""
    return Path.cwd() / ".brain"


@dataclass(frozen=True)
class Config:
    vault_path: Path
    index_dir: Path
    project_path: Path | None = None

    def __post_init__(self):
        root = self.vault_path.expanduser().resolve()
        index = self.index_dir.expanduser().resolve()
        if not root.is_dir():
            raise VaultError(f"el vault no es un directorio válido: {root}")
        if index.is_relative_to(root):
            raise VaultError("BRAIN_INDEX_DIR debe estar fuera del vault")
        if index.exists() and not index.is_dir():
            raise VaultError(f"BRAIN_INDEX_DIR no es un directorio: {index}")
        object.__setattr__(self, "vault_path", root)
        object.__setattr__(self, "index_dir", index)

    @classmethod
    def from_project(cls, project: Path | str, *, index_dir: str | None = None):
        """Carga solo brain.toml del proyecto explícito, sin heredar env ni padres."""
        root = Path(project).expanduser().resolve()
        if not root.is_dir():
            raise VaultError(f"el proyecto no es un directorio válido: {root}")
        path = root / "brain.toml"
        if not path.resolve().is_relative_to(root):
            raise VaultError(f"brain.toml debe estar dentro del proyecto: {root}")
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise VaultError(
                f"no se pudo leer {path}: {exc}; configura el vault de este proyecto "
                "(no se usará VAULT_PATH global)"
            ) from exc
        values = data.get("brain")
        if set(data) != {"brain"} or not isinstance(values, dict):
            raise VaultError(f"{path}: se requiere únicamente la tabla [brain]")
        if set(values) - {"vault", "index_dir"}:
            raise VaultError(f"{path}: claves permitidas: vault, index_dir")
        vault = cls._project_path(values.get("vault"), root, "vault")
        if index_dir is not None:
            index = cls._project_path(index_dir, root, "index_dir")
        elif "index_dir" in values:
            index = cls._project_path(values["index_dir"], root, "index_dir")
        else:
            identity = hashlib.sha256(f"{root}\0{vault}".encode()).hexdigest()
            index = root / ".brain" / "projects" / identity
        return cls(vault, index, root)

    @staticmethod
    def _project_path(value, root: Path, field: str) -> Path:
        if not isinstance(value, str) or not value.strip() or "\0" in value:
            raise VaultError(f"brain.toml: {field} debe ser una ruta no vacía")
        path = Path(value).expanduser()
        return (path if path.is_absolute() else root / path).resolve()

    @classmethod
    def from_env(cls):
        vault = os.environ.get("VAULT_PATH")
        if not vault:
            raise VaultError("VAULT_PATH no está definida: el brain no sabe dónde está el vault")
        return cls(Path(vault), Path(os.environ.get("BRAIN_INDEX_DIR") or default_index_dir()))
