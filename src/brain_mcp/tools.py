"""Brain MCP tools over the vault.

Docstrings are the MCP contract: they are shown to and written for the agent.
Semantic vault errors are exposed as `ToolError` with useful
messages, never raw strings.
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
# Adapter for existing consumers. The CLI creates its own instance.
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
    """Convert semantic vault errors into ToolError."""

    def run(*args, **kwargs):
        try:
            return vault_op(*args, **kwargs)
        except (VaultError, OSError, UnicodeError) as exc:
            raise ToolError(str(exc)) from exc

    return run


def _note_as_text(note: Note) -> str:
    """Render a complete note (frontmatter + body) for the agent."""
    tags = ", ".join(note.tags)
    lines = [f"# {note.title} ({note.path})", f"tags: {tags}", f"revision: {note.revision}"]
    if "created" in note.frontmatter:
        lines.append(f"created: {note.frontmatter['created']}")
    lines += ["", dump_frontmatter(note.frontmatter, note.content).rstrip()]
    return "\n".join(lines).strip() + "\n"


def register(mcp, runtime: BrainRuntime | None = None):
    """Register tools with the instance's own resources."""
    runtime = runtime if runtime is not None else _default_runtime

    @mcp.tool
    def search(query: str) -> str:
        """Search vault notes using hybrid search (FTS5 + vector semantic search).

        Combine a full-text index (literal matches in titles, tags, and
        content) with embedding-based semantic search (meaning, not just
        exact words). Return fused results with a score and snippet.
        Indexes are automatically reindexed if the vault changed.

        Args:
            query: search text in natural language.

        Returns:
            List of matching notes with their path, title, score, and snippet.
        """

        def run():
            with runtime.lock:
                runtime.get_vault()
                if not query.strip():
                    raise ToolError("the search query cannot be empty")
                return _hybrid_search(
                    runtime.get_index(), runtime.get_semantic, query, runtime=runtime
                )

        return _guard(run)()

    @mcp.tool
    def read_note(path: str) -> str:
        """Read a vault note and return its full content (frontmatter and body).

        Args:
            path: relative path of the note within the vault (e.g., "notes/ideas.md").

        Returns:
            The note's title, tags, dates, and content.
        """
        vault = _guard(runtime.get_vault)()
        return _guard(lambda: _note_as_text(vault.read_note(path)))()

    @mcp.tool
    def create_note(path: str, content: str, tags: list[str] | None = None) -> str:
        """Create a new vault note with automatic frontmatter (title, created, tags).

        Args:
            path: relative path of the new note (e.g., "notes/new-idea.md").
            content: note body (may include `##` sections).
            tags: optional tags for the frontmatter.

        Returns:
            Confirmation with the path of the created note.
        """
        vault = _guard(runtime.get_vault)()
        note = _guard(vault.create_note)(path, content, tags=tags)
        return f"note created: {note.path}"

    @mcp.tool
    def update_note(
        path: str, text: str, heading: str | None = None, expected_revision: str | None = None
    ) -> str:
        """Update an existing note: append text or replace a section.

        Args:
            path: relative path of the note.
            expected_revision: revision from read_note; reject the edit if it changed.
            text: text to append or use to replace the section.
            heading: if an existing `## heading` is specified, replace its content
                with `text`; if the section does not exist, append it to the
                end. If omitted, append `text` to the end of the note.

        Returns:
            Confirmation with the path of the updated note.
        """
        vault = _guard(runtime.get_vault)()
        if heading is None:
            _guard(vault.append_to_note)(path, text, expected_revision=expected_revision)
        else:
            _guard(vault.update_section)(path, heading, text, expected_revision=expected_revision)
        return f"note updated: {path}"

    @mcp.tool
    def get_backlinks(path: str) -> str:
        """Return notes linking to a given note (graph backlinks).

        Args:
            path: relative path of the note (e.g., "notes/ideas.md").

        Returns:
            List of notes linking to the note, including the line containing the link.
        """
        vault = _guard(runtime.get_vault)()
        _guard(vault.read_note)(path)  # validate that the note exists
        links = _guard(find_backlinks)(vault, path)
        return "\n".join(links) if links else f"no backlinks for: {path}"

    @mcp.tool
    def get_tags() -> str:
        """List vault tags aggregated by frequency (tag: count).

        Returns:
            Tags ordered from most to least used, with their note counts.
        """
        vault = _guard(runtime.get_vault)()
        tags = _guard(collect_tags)(vault)
        if not tags:
            return "the vault has no tags"
        return "\n".join(f"{tag}: {count}" for tag, count in tags)

    @mcp.tool
    def daily_summary(date: str) -> str:
        """Compose a daily summary: the daily note for that date and its tasks.

        Args:
            date: date in YYYY-MM-DD format (e.g., "2026-09-30").

        Returns:
            Daily note content with the list of tasks for the day.
        """
        vault = _guard(runtime.get_vault)()
        return _guard(daily_summary_impl)(vault, date)

    @mcp.tool
    def list_recent(limit: int = 10) -> str:
        """List the most recently modified notes in the vault.

        Args:
            limit: maximum number of notes to return (default 10).

        Returns:
            Paths of the most recent notes, from newest to oldest.
        """
        vault = _guard(runtime.get_vault)()
        paths = _guard(vault.list_recent)(limit)
        return "\n".join(paths) if paths else "the vault has no notes"


_RRF_K = 60
_SEMANTIC_MIN_SCORE = 0.3  # cosine similarity threshold for vector results


def _hybrid_search(
    index: FtsIndex,
    semantic: SemanticIndex | Callable[[], SemanticIndex],
    query: str,
    *,
    runtime: BrainRuntime | None = None,
) -> str:
    """Hybrid search: FTS5 + vectors, merged using Reciprocal Rank Fusion."""
    if not query.strip():
        raise ToolError("the search query cannot be empty")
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
        logger.warning("semantic search degraded: %s", exc)
        if not fts_hits:
            raise ToolError(
                "semantic search unavailable and no literal matches; "
                "check the local model and try again"
            ) from exc
        sem_hits = []
    if not fts_hits and not sem_hits:
        return f"no results for: {query}"
    lines = []
    for path, score, fts_hit in _rrf_fuse(fts_hits, sem_hits):
        lines.append(f"- {path} — {fts_hit.title if fts_hit else path} (score: {score:.4f})")
        if fts_hit and fts_hit.snippet:
            lines.append(f"  {fts_hit.snippet}")
    return "\n".join(lines)


def _rrf_fuse(fts_hits, sem_hits, limit: int = 10):
    """Merge two rankings with RRF: score = Σ 1/(k + rank). Return (path, score, fts_hit)."""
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
