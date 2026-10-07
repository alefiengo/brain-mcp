"""Tools MCP del brain sobre el vault.

Los docstrings son contrato MCP: se muestran al agente, se redactan para él.
Los errores semánticos del vault se exponen como `ToolError` con mensajes
útiles, nunca strings crudos.
"""

import logging
import os
from collections.abc import Callable
from pathlib import Path

from fastmcp.exceptions import ToolError

from brain_mcp.config import Config, default_index_dir
from brain_mcp.daily import daily_summary as daily_summary_impl
from brain_mcp.graph import collect_tags, find_backlinks
from brain_mcp.index import FtsIndex
from brain_mcp.runtime import BrainRuntime
from brain_mcp.semantic import SemanticIndex
from brain_mcp.vault import Note, Vault, VaultError, dump_frontmatter

logger = logging.getLogger(__name__)
# Adaptador para los consumidores existentes. La CLI crea su propia instancia.
_default_runtime = BrainRuntime()


def set_vault(vault: Vault | None) -> None:
    _default_runtime.vault = vault


def set_index(index: FtsIndex | None) -> None:
    if _default_runtime.fts is not None and _default_runtime.fts is not index:
        _default_runtime.fts.close()
    _default_runtime.fts = index


def set_semantic(index: SemanticIndex | None) -> None:
    if _default_runtime.semantic is not None and _default_runtime.semantic is not index:
        _default_runtime.semantic.close()
    _default_runtime.semantic = index


def get_index() -> FtsIndex:
    _default_runtime.index_dir = index_dir()
    return _guard(_default_runtime.get_index)()


def get_semantic() -> SemanticIndex:
    _default_runtime.index_dir = index_dir()
    return _guard(_default_runtime.get_semantic)()


def index_dir() -> Path:
    env = os.environ.get("BRAIN_INDEX_DIR")
    return Path(env).expanduser().resolve() if env else default_index_dir()


def get_vault() -> Vault:
    return _guard(_default_runtime.get_vault)()


def configure_from_env() -> None:
    config = Config.from_env()
    _default_runtime.close()
    _default_runtime.vault = Vault(config.vault_path, backup_dir=config.index_dir)
    _default_runtime.index_dir = config.index_dir


def _guard(vault_op):
    """Convierte errores semánticos del vault en ToolError."""

    def run(*args, **kwargs):
        try:
            return vault_op(*args, **kwargs)
        except (VaultError, OSError, UnicodeError) as exc:
            raise ToolError(str(exc)) from exc

    return run


def _note_as_text(note: Note) -> str:
    """Renderiza una nota completa (frontmatter + cuerpo) para el agente."""
    tags = ", ".join(note.tags)
    lines = [f"# {note.title} ({note.path})", f"tags: {tags}", f"revision: {note.revision}"]
    if "created" in note.frontmatter:
        lines.append(f"created: {note.frontmatter['created']}")
    lines += ["", dump_frontmatter(note.frontmatter, note.content).rstrip()]
    return "\n".join(lines).strip() + "\n"


def register(mcp, runtime: BrainRuntime | None = None):
    """Registra las tools con recursos propios de la instancia."""
    runtime = runtime if runtime is not None else _default_runtime

    @mcp.tool
    def search(query: str) -> str:
        """Busca notas en el vault con búsqueda híbrida (FTS5 + semántica vectorial).

        Combina un índice full-text (coincidencias literales en título, tags y
        contenido) con búsqueda semántica por embeddings (significado, no solo
        palabras exactas). Devuelve resultados fusionados con score y snippet.
        Los índices se re-indexan automáticamente si el vault cambió.

        Args:
            query: texto a buscar, en lenguaje natural.

        Returns:
            Lista de notas encontradas con su ruta, título, score y extracto.
        """

        def run():
            with runtime.lock:
                runtime.get_vault()
                if not query.strip():
                    raise ToolError("la búsqueda no puede estar vacía")
                return _hybrid_search(
                    runtime.get_index(), runtime.get_semantic, query, runtime=runtime
                )

        return _guard(run)()

    @mcp.tool
    def read_note(path: str) -> str:
        """Lee una nota del vault y devuelve su contenido completo (frontmatter y cuerpo).

        Args:
            path: ruta relativa de la nota dentro del vault (ej: "notes/ideas.md").

        Returns:
            Título, tags, fechas y contenido de la nota.
        """
        vault = _guard(runtime.get_vault)()
        return _guard(lambda: _note_as_text(vault.read_note(path)))()

    @mcp.tool
    def create_note(path: str, content: str, tags: list[str] | None = None) -> str:
        """Crea una nota nueva en el vault con frontmatter automático (title, created, tags).

        Args:
            path: ruta relativa de la nueva nota (ej: "notes/nueva-idea.md").
            content: cuerpo de la nota (puede incluir secciones con `##`).
            tags: tags opcionales para el frontmatter.

        Returns:
            Confirmación con la ruta de la nota creada.
        """
        vault = _guard(runtime.get_vault)()
        note = _guard(vault.create_note)(path, content, tags=tags)
        return f"nota creada: {note.path}"

    @mcp.tool
    def update_note(
        path: str, text: str, heading: str | None = None, expected_revision: str | None = None
    ) -> str:
        """Actualiza una nota existente: agrega texto al final o reemplaza una sección.

        Args:
            path: ruta relativa de la nota.
            expected_revision: revisión de read_note; si cambió, rechaza la edición.
            text: texto a agregar o con el que reemplazar la sección.
            heading: si se indica un `## heading` existente, su contenido se
                reemplaza por `text`; si no existe la sección, se agrega al
                final. Si no se indica, `text` se agrega al final de la nota.

        Returns:
            Confirmación con la ruta de la nota actualizada.
        """
        vault = _guard(runtime.get_vault)()
        if heading is None:
            _guard(vault.append_to_note)(path, text, expected_revision=expected_revision)
        else:
            _guard(vault.update_section)(path, heading, text, expected_revision=expected_revision)
        return f"nota actualizada: {path}"

    @mcp.tool
    def get_backlinks(path: str) -> str:
        """Devuelve las notas que enlazan a una nota dada (backlinks del grafo).

        Args:
            path: ruta relativa de la nota (ej: "notes/ideas.md").

        Returns:
            Lista de notas que enlazan a la nota, con la línea del enlace.
        """
        vault = _guard(runtime.get_vault)()
        _guard(vault.read_note)(path)  # valida existencia de la nota
        links = _guard(find_backlinks)(vault, path)
        return "\n".join(links) if links else f"sin backlinks para: {path}"

    @mcp.tool
    def get_tags() -> str:
        """Lista los tags del vault agregados por frecuencia (tag: cantidad).

        Returns:
            Tags ordenados del más al menos usado, con su cantidad de notas.
        """
        vault = _guard(runtime.get_vault)()
        tags = _guard(collect_tags)(vault)
        if not tags:
            return "el vault no tiene tags"
        return "\n".join(f"{tag}: {count}" for tag, count in tags)

    @mcp.tool
    def daily_summary(date: str) -> str:
        """Compone el resumen de un día: la daily note de esa fecha y sus tareas.

        Args:
            date: fecha en formato YYYY-MM-DD (ej: "2026-09-30").

        Returns:
            Contenido de la daily note con la lista de tareas del día.
        """
        vault = _guard(runtime.get_vault)()
        return _guard(daily_summary_impl)(vault, date)

    @mcp.tool
    def list_recent(limit: int = 10) -> str:
        """Lista las notas modificadas más recientemente en el vault.

        Args:
            limit: cantidad máxima de notas a devolver (default 10).

        Returns:
            Rutas de las notas más recientes, de la más nueva a la más vieja.
        """
        vault = _guard(runtime.get_vault)()
        paths = _guard(vault.list_recent)(limit)
        return "\n".join(paths) if paths else "el vault no tiene notas"


_RRF_K = 60
_SEMANTIC_MIN_SCORE = 0.3  # umbral de similitud coseno para resultados vectoriales


def _hybrid_search(
    index: FtsIndex,
    semantic: SemanticIndex | Callable[[], SemanticIndex],
    query: str,
    *,
    runtime: BrainRuntime | None = None,
) -> str:
    """Búsqueda híbrida: FTS5 + vectorial, fusionadas con Reciprocal Rank Fusion."""
    if not query.strip():
        raise ToolError("la búsqueda no puede estar vacía")
    index.reindex(incremental=True)
    fts_hits = index.search(query, limit=10)
    try:
        semantic = semantic() if callable(semantic) else semantic
        semantic.reindex(incremental=True)
        sem_hits = [
            hit for hit in semantic.search(query, limit=10) if hit.score >= _SEMANTIC_MIN_SCORE
        ]
        if runtime is not None:
            runtime.semantic_error = None
    except VaultError as exc:
        if runtime is not None:
            runtime.semantic_error = str(exc)
        logger.warning("búsqueda semántica degradada: %s", exc)
        if not fts_hits:
            raise ToolError(
                "búsqueda semántica no disponible y sin coincidencias literales; "
                "revisa el modelo local y vuelve a intentar"
            ) from exc
        sem_hits = []
    if not fts_hits and not sem_hits:
        return f"sin resultados para: {query}"
    lines = []
    for path, score, fts_hit in _rrf_fuse(fts_hits, sem_hits):
        lines.append(f"- {path} — {fts_hit.title if fts_hit else path} (score: {score:.4f})")
        if fts_hit and fts_hit.snippet:
            lines.append(f"  {fts_hit.snippet}")
    return "\n".join(lines)


def _rrf_fuse(fts_hits, sem_hits, limit: int = 10):
    """Fusiona dos rankings con RRF: score = Σ 1/(k + rank). Devuelve (path, score, fts_hit)."""
    fused: dict[str, list] = {}
    for rank, hit in enumerate(fts_hits, start=1):
        data = fused.setdefault(hit.path, [None, 0.0, None])
        data[0] = hit
        data[1] += 1 / (_RRF_K + rank)
    for rank, hit in enumerate(sem_hits, start=1):
        data = fused.setdefault(hit.path, [None, 0.0, None])
        data[2] = hit
        data[1] += 1 / (_RRF_K + rank)
    ranked = sorted(fused.items(), key=lambda item: -item[1][1])[:limit]
    return [(path, data[1], data[0] or data[2]) for path, data in ranked]
