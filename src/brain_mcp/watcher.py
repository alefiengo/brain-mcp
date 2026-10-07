"""Vault watcher: watch changes and reindex indexes in the background.

The vault remains the source of truth: the watcher only triggers
incremental reindexing of derived indexes when
`.md` files change. Watching and reindexing run in a single
background thread, which exits when it receives the stop signal.
"""

import logging
import threading

from watchfiles import watch

from brain_mcp.index import FtsIndex
from brain_mcp.semantic import SemanticIndex
from brain_mcp.vault import Vault

logger = logging.getLogger(__name__)


def _md_only(_change, path: str) -> bool:
    """Filter events: Markdown files only."""
    return path.endswith(".md")


class VaultWatcher:
    """Watch the vault and reindex FTS5/vector indexes in background threads."""

    def __init__(
        self,
        vault: Vault,
        fts: FtsIndex | None = None,
        semantic: SemanticIndex | None = None,
        debounce_ms: int = 300,
    ):
        self.vault = vault
        self.fts = fts
        self.semantic = semantic
        self.debounce_ms = debounce_ms
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._reindex_lock = threading.Lock()
        self.reindex_count = 0
        self.last_error: str | None = None

    def reindex(self) -> None:
        """Reindex configured indexes incrementally based on content."""
        with self._reindex_lock:
            if self.fts is not None:
                self.fts.reindex(incremental=True)
            if self.semantic is not None:
                self.semantic.reindex(incremental=True)
            self.reindex_count += 1
            self.last_error = None

    def _run(self) -> None:
        try:
            for _changes in watch(
                self.vault.root,
                watch_filter=_md_only,
                debounce=self.debounce_ms,
                step=100,
                stop_event=self._stop,
                yield_on_timeout=True,
                rust_timeout=1000,
            ):
                if self._stop.is_set():
                    break
                try:
                    self.reindex()
                except Exception as exc:
                    self.last_error = str(exc)
                    logger.exception("reindexing failed; will retry on the next scan")
        except Exception as exc:
            self.last_error = str(exc)
            logger.exception("vault watcher stopped due to an error")

    @property
    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Start the watcher. Initial reindexing runs in the calling thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self.reindex()
        self._thread = threading.Thread(target=self._run, name="vault-watcher", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Stop the watcher and wait for the thread."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            if self._thread.is_alive():
                raise TimeoutError("the watcher is still finishing reindexing")
            self._thread = None
