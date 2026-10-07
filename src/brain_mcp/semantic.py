"""Índice de búsqueda semántica local: fastembed + sqlite-vec.

Embeddings locales (sin red en runtime una vez descargado el modelo) y
vector store en sqlite-vec. Índice persistente fuera del vault, en
`<directorio-de-indices>/index.db`.
"""

import logging
import threading
from dataclasses import dataclass
from pathlib import Path

import apsw
import numpy as np
import sqlite_vec
from fastembed import TextEmbedding

from brain_mcp.index_state import bind_vault, ensure_digest, synchronized
from brain_mcp.vault import Note, NoteNotFoundError, Vault, VaultError

logger = logging.getLogger(__name__)

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
EMBED_DIM = 384
_MAX_CHARS = 1000  # límite de chars por nota al embeber (seq len del modelo)


@dataclass
class SemanticHit:
    """Un resultado de búsqueda semántica."""

    path: str
    title: str
    score: float  # similitud coseno, más alto = más parecido
    snippet: str = ""


class SemanticIndex:
    """Índice vectorial persistente (sqlite-vec) sobre un vault."""

    def __init__(self, vault: Vault, db_path: Path | str):
        self._lock = threading.RLock()
        self.vault = vault
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # apsw: el sqlite3 de este Python no soporta cargar extensiones
        self._conn = apsw.Connection(str(self.db_path))
        try:
            self._conn.enableloadextension(True)
            self._conn.loadextension(sqlite_vec.loadable_path())
            self._conn.enableloadextension(False)
            self._conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS embeddings USING vec0("
                "embedding float[384] distance_metric=cosine)"
            )
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS meta ("
                "path TEXT PRIMARY KEY, rowid INTEGER, mtime REAL NOT NULL)"
            )
            bind_vault(self._conn, vault.root, ("embeddings", "meta"))
            ensure_digest(self._conn)
            self._model: TextEmbedding | None = None
        except Exception:
            self._conn.close()
            raise

    @property
    @synchronized
    def model(self) -> TextEmbedding:
        """Modelo de embeddings local, cargado on demand."""
        if self._model is None:
            self._model = TextEmbedding(MODEL_NAME)
        return self._model

    def _embed(self, texts: list[str]) -> list[bytes]:
        """Embeddings como blobs float32 (formato que espera sqlite-vec)."""
        try:
            return [np.asarray(v, dtype=np.float32).tobytes() for v in self.model.embed(texts)]
        except Exception as exc:
            raise VaultError(f"modelo semántico no disponible: {exc}") from exc

    @staticmethod
    def _to_text(title: str, tags: list[str], content: str) -> str:
        tags_text = " ".join(tags)
        return f"{title}\n{tags_text}\n{content[:_MAX_CHARS]}".strip()

    @synchronized
    def reindex(self, *, incremental: bool = True) -> int:
        """Actualiza el índice. Con `incremental`, solo re-embibe notas cuyo contenido cambió."""
        pending = []
        current = set()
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
        embeddings = (
            self._embed([self._to_text(note.title, note.tags, note.content) for note, _ in pending])
            if pending
            else []
        )
        with self._conn:
            for (note, mtime), vector in zip(pending, embeddings, strict=True):
                self._index_note(note, mtime, vector)
            stale = [
                (path, rowid)
                for path, rowid in self._conn.execute("SELECT path, rowid FROM meta")
                if path not in current
            ]
            for path, rowid in stale:
                self._conn.execute("DELETE FROM embeddings WHERE rowid = ?", (rowid,))
                self._conn.execute("DELETE FROM meta WHERE path = ?", (path,))
        return len(pending)

    def _index_note(self, note: Note, mtime: float, vector: bytes) -> None:
        old = self._conn.execute("SELECT rowid FROM meta WHERE path = ?", (note.path,)).fetchone()
        if old:
            self._conn.execute("DELETE FROM embeddings WHERE rowid = ?", (old[0],))
        self._conn.execute("INSERT INTO embeddings (embedding) VALUES (?)", (vector,))
        rowid = self._conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        self._conn.execute(
            "INSERT OR REPLACE INTO meta (path, rowid, mtime, digest) VALUES (?, ?, ?, ?)",
            (note.path, rowid, mtime, note.revision),
        )

    @synchronized
    def search(self, query: str, limit: int = 10) -> list[SemanticHit]:
        """Búsqueda por similitud semántica (KNN por coseno)."""
        if not query.strip():
            return []
        (query_vec,) = self._embed([query])
        rows = self._conn.execute(
            """
            SELECT meta.path, meta.rowid, distance
            FROM embeddings
            JOIN meta ON meta.rowid = embeddings.rowid
            WHERE embeddings.embedding MATCH ?
              AND k = ?
            ORDER BY distance
            """,
            (query_vec, limit),
        ).fetchall()
        hits = []
        for path, _rowid, distance in rows:
            try:
                note = self.vault.read_note(path)
            except NoteNotFoundError:
                continue
            hits.append(
                SemanticHit(
                    path=path,
                    title=note.title,
                    score=1.0 - distance,
                    snippet=note.content.strip()[:200],
                )
            )
        return hits

    @synchronized
    def close(self) -> None:
        self._conn.close()

    @synchronized
    def __len__(self) -> int:
        return self._conn.execute("SELECT count(*) FROM meta").fetchone()[0]
