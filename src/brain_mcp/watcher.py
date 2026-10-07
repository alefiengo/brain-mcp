"""Watcher del vault: observa cambios y re-indexa los índices en background.

El vault sigue siendo la fuente de verdad: el watcher solo dispara
re-indexaciones incrementales de los índices derivados cuando cambian
archivos `.md`. La observación y re-indexación corren en un único
thread de background, que termina al recibir la señal de parada.
"""

import logging
import threading

from watchfiles import watch

from brain_mcp.index import FtsIndex
from brain_mcp.semantic import SemanticIndex
from brain_mcp.vault import Vault

logger = logging.getLogger(__name__)


def _md_only(_change, path: str) -> bool:
    """Filtra eventos: solo archivos Markdown."""
    return path.endswith(".md")


class VaultWatcher:
    """Observa el vault y re-indexa FTS5/vectorial en threads de background."""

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
        """Re-indexa (incremental por contenido) los índices configurados."""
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
                    logger.exception("re-indexación fallida; se reintentará en el próximo escaneo")
        except Exception as exc:
            self.last_error = str(exc)
            logger.exception("watcher del vault detenido por error")

    @property
    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Arranca el watcher. El re-index inicial corre en el thread llamador."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self.reindex()
        self._thread = threading.Thread(target=self._run, name="vault-watcher", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Detiene el watcher y espera al thread."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            if self._thread.is_alive():
                raise TimeoutError("el watcher todavía está terminando la re-indexación")
            self._thread = None
