"""Recursos de una instancia del servidor, con propiedad y cierre explícitos."""

import sqlite3
import threading
from contextlib import ExitStack

import apsw

from brain_mcp.config import Config, default_index_dir
from brain_mcp.index import FtsIndex
from brain_mcp.semantic import SemanticIndex
from brain_mcp.vault import Vault, VaultError
from brain_mcp.watcher import VaultWatcher


class BrainRuntime:
    def __init__(self, config: Config | None = None):
        self.lock = threading.RLock()
        self.project_path = config.project_path if config else None
        self.vault = Vault(config.vault_path, backup_dir=config.index_dir) if config else None
        self.index_dir = config.index_dir if config else default_index_dir()
        self.fts: FtsIndex | None = None
        self.semantic: SemanticIndex | None = None
        self.watcher: VaultWatcher | None = None
        self.semantic_error: str | None = None
        self._lease: sqlite3.Connection | None = None

    def get_vault(self) -> Vault:
        if self.vault is None:
            raise VaultError("vault no configurado: se necesita VAULT_PATH")
        return self.vault

    def get_index(self) -> FtsIndex:
        with self.lock:
            vault = self.get_vault()
            if self.fts is not None and self.fts.vault is not vault:
                path = self.fts.db_path
                self.fts.close()
                self.fts = None
                self.fts = self._open_index(FtsIndex, vault, path)
            if self.fts is None:
                self.fts = self._open_index(FtsIndex, vault, self.index_dir / "fts.db")
            return self.fts

    def get_semantic(self) -> SemanticIndex:
        with self.lock:
            vault = self.get_vault()
            if self.semantic is not None and self.semantic.vault is not vault:
                path = self.semantic.db_path
                self.semantic.close()
                self.semantic = None
                self.semantic = self._open_index(SemanticIndex, vault, path)
            if self.semantic is None:
                self.semantic = self._open_index(SemanticIndex, vault, self.index_dir / "index.db")
            if self.watcher is not None:
                self.watcher.semantic = self.semantic
            return self.semantic

    @staticmethod
    def _open_index(index_type, vault, path):
        try:
            return index_type(vault, path)
        except (OSError, sqlite3.Error, apsw.Error) as exc:
            raise VaultError(f"no se pudo abrir el índice {path}: {exc}") from exc

    def start(self) -> None:
        with self.lock:
            if self._lease is not None:
                return
            self.get_vault()
            try:
                self.index_dir.mkdir(parents=True, exist_ok=True)
                self._lease = sqlite3.connect(
                    self.index_dir / "session.db", timeout=0.1, check_same_thread=False
                )
                self._lease.execute("BEGIN EXCLUSIVE")
                self.watcher = VaultWatcher(self.get_vault(), fts=self.get_index())
                # Los embeddings se cargan al buscar; el arranque funciona sin modelo/red.
                self.watcher.start()
            except (OSError, sqlite3.Error) as exc:
                self.close()
                raise VaultError(
                    f"no se pudo abrir BRAIN_INDEX_DIR (ocupado o inaccesible): {exc}"
                ) from exc
            except Exception:
                self.close()
                raise

    def close(self) -> None:
        with self.lock:
            # Si vence el timeout, preservar recursos: el worker aún puede usarlos.
            if self.watcher is not None:
                self.watcher.stop()
                self.watcher = None
            with ExitStack() as resources:
                if self._lease is not None:
                    resources.callback(self._lease.close)
                    self._lease = None
                if self.fts is not None:
                    resources.callback(self.fts.close)
                    self.fts = None
                if self.semantic is not None:
                    resources.callback(self.semantic.close)
                    self.semantic = None

    def status(self) -> str:
        with self.lock:
            semantic = (
                "degradada"
                if self.semantic_error
                else "lista"
                if self.semantic is not None
                else "sin cargar"
            )
            watcher = "detenido"
            if self.watcher is not None:
                watcher = "activo" if self.watcher.is_alive else "detenido"
                if self.watcher.last_error:
                    watcher += f"; último error: {self.watcher.last_error}"
            vault = "configurado" if self.vault else "sin configurar"
            context = (
                f"; proyecto={self.project_path or 'modo env'}; "
                f"ruta_vault={self.vault.root if self.vault else 'sin configurar'}; "
                f"índices={self.index_dir}"
            )
            return f"brain-mcp: vault={vault}; semántica={semantic}; watcher={watcher}{context}"

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_exc):
        self.close()
