"""Índice de búsqueda full-text del vault con SQLite FTS5.

El índice es un artefacto derivado: vive fuera del vault (default
`<directorio-de-indices>/fts.db`) y nunca guarda contenido como fuente de verdad.
Se re-indexa on demand, con modo incremental por digest del contenido.
"""

import logging
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

from brain_mcp.index_state import bind_vault, ensure_digest, synchronized
from brain_mcp.vault import Note, NoteNotFoundError, Vault

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (path TEXT PRIMARY KEY, mtime REAL NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS notes USING fts5(
    path UNINDEXED,
    title,
    tags,
    body
);
"""


@dataclass
class SearchHit:
    """Un resultado de búsqueda full-text."""

    path: str
    title: str
    snippet: str
    score: float


class FtsIndex:
    """Índice FTS5 (título + tags + contenido) sobre un vault."""

    def __init__(self, vault: Vault, db_path: Path | str):
        self._lock = threading.RLock()
        self.vault = vault
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        try:
            self._conn.executescript(_SCHEMA)
            bind_vault(self._conn, vault.root, ("notes", "meta"))
            ensure_digest(self._conn)
        except Exception:
            self._conn.close()
            raise

    @synchronized
    def reindex(self, *, incremental: bool = True) -> int:
        """Actualiza el índice. Con `incremental`, solo toca notas cuyo contenido cambió.

        Returns:
            Cantidad de notas (re)indexadas en esta corrida.
        """
        current = set()
        pending = []
        for rel in self.vault.list_notes():
            try:
                note = self.vault.read_note(rel)
                mtime = self.vault.resolve(rel).stat().st_mtime
            except (NoteNotFoundError, FileNotFoundError):
                continue
            current.add(rel)
            row = self._conn.execute("SELECT digest FROM meta WHERE path = ?", (rel,)).fetchone()
            if incremental and row and row[0] == note.revision:
                continue
            pending.append((note, mtime))
        with self._conn:
            for note, mtime in pending:
                self._index_note(note, mtime)
            stale = [p for (p,) in self._conn.execute("SELECT path FROM meta") if p not in current]
            for rel in stale:
                self._conn.execute("DELETE FROM notes WHERE path = ?", (rel,))
                self._conn.execute("DELETE FROM meta WHERE path = ?", (rel,))
        return len(pending)

    def _index_note(self, note: Note, mtime: float) -> None:
        self._conn.execute("DELETE FROM notes WHERE path = ?", (note.path,))
        self._conn.execute(
            "INSERT INTO notes (path, title, tags, body) VALUES (?, ?, ?, ?)",
            (note.path, note.title, " ".join(note.tags), note.content),
        )
        self._conn.execute(
            "INSERT OR REPLACE INTO meta (path, mtime, digest) VALUES (?, ?, ?)",
            (note.path, mtime, note.revision),
        )

    @synchronized
    def search(self, query: str, limit: int = 10) -> list[SearchHit]:
        """Busca por título, tags y contenido. Devuelve hits ordenados por score."""
        terms = query.strip().split()
        if not terms:
            return []
        match_query = " ".join('"' + t.replace('"', '""') + '"' for t in terms)
        rows = self._conn.execute(
            """
            SELECT path, title,
                   snippet(notes, 3, '[', ']', '…', 12) AS snip,
                   bm25(notes) AS score
            FROM notes
            WHERE notes MATCH ?
            ORDER BY score
            LIMIT ?
            """,
            (match_query, limit),
        ).fetchall()
        return [SearchHit(path=r[0], title=r[1], snippet=r[2], score=r[3]) for r in rows]

    @synchronized
    def close(self) -> None:
        self._conn.close()

    @synchronized
    def __len__(self) -> int:
        return self._conn.execute("SELECT count(*) FROM notes").fetchone()[0]
