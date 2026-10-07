"""Synchronization and vault ownership of derived indexes."""

import sqlite3
from functools import wraps

import apsw

from brain_mcp.vault import VaultError


def synchronized(operation):
    """Serialize complete operations on a shared connection."""

    @wraps(operation)
    def run(self, *args, **kwargs):
        with self._lock:
            try:
                if operation.__name__ != "close":
                    row = self._conn.execute("SELECT root FROM vault_identity").fetchone()
                    if row is None or row[0] != str(self.vault.root):
                        raise VaultError(
                            "the index belongs to another vault; use a different BRAIN_INDEX_DIR"
                        )
                return operation(self, *args, **kwargs)
            except (sqlite3.Error, apsw.Error) as exc:
                raise VaultError(f"index error {self.db_path}: {exc}") from exc

    return run


def bind_vault(connection, root, tables: tuple[str, ...]) -> None:
    """Invalidate old or unidentified data before reusing a database."""
    with connection:
        connection.execute("CREATE TABLE IF NOT EXISTS vault_identity (root TEXT NOT NULL)")
        row = connection.execute("SELECT root FROM vault_identity").fetchone()
        if row and row[0] == str(root):
            return
        for table in tables:
            connection.execute(f"DELETE FROM {table}")
        connection.execute("DELETE FROM vault_identity")
        connection.execute("INSERT INTO vault_identity (root) VALUES (?)", (str(root),))


def ensure_digest(connection) -> None:
    """Migrate older indexes without turning the cache into a source of truth."""
    columns = {row[1] for row in connection.execute("PRAGMA table_info(meta)")}
    if "digest" not in columns:
        connection.execute("ALTER TABLE meta ADD COLUMN digest TEXT")
