"""Sincronización y pertenencia al vault de los índices derivados."""

import sqlite3
from functools import wraps

import apsw

from brain_mcp.vault import VaultError


def synchronized(operation):
    """Serializa operaciones completas sobre una conexión compartida."""

    @wraps(operation)
    def run(self, *args, **kwargs):
        with self._lock:
            try:
                if operation.__name__ != "close":
                    row = self._conn.execute("SELECT root FROM vault_identity").fetchone()
                    if row is None or row[0] != str(self.vault.root):
                        raise VaultError(
                            "el índice pertenece a otro vault; usa otro BRAIN_INDEX_DIR"
                        )
                return operation(self, *args, **kwargs)
            except (sqlite3.Error, apsw.Error) as exc:
                raise VaultError(f"error del índice {self.db_path}: {exc}") from exc

    return run


def bind_vault(connection, root, tables: tuple[str, ...]) -> None:
    """Invalida datos antiguos o sin identidad antes de reutilizar una base."""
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
    """Migra índices anteriores sin convertir el caché en fuente de verdad."""
    columns = {row[1] for row in connection.execute("PRAGMA table_info(meta)")}
    if "digest" not in columns:
        connection.execute("ALTER TABLE meta ADD COLUMN digest TEXT")
