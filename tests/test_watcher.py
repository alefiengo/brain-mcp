"""Tests del watcher: cambios del vault reflejados en los índices."""

import time

import pytest

from brain_mcp.index import FtsIndex
from brain_mcp.semantic import SemanticIndex
from brain_mcp.watcher import VaultWatcher, _md_only


def wait_for(predicate, timeout: float = 15.0, interval: float = 0.2) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


@pytest.fixture
def watcher(tmp_vault, tmp_path):
    fts = FtsIndex(tmp_vault, tmp_path / ".brain" / "fts.db")
    idx = VaultWatcher(tmp_vault, fts=fts, debounce_ms=100)
    idx.start()
    yield idx
    idx.stop()
    fts.close()


def test_md_filter():
    assert _md_only(None, "/vault/notes/a.md")
    assert not _md_only(None, "/vault/notes/a.txt")


def test_initial_reindex_on_start(tmp_vault, tmp_path):
    fts = FtsIndex(tmp_vault, tmp_path / ".brain" / "fts.db")
    idx = VaultWatcher(tmp_vault, fts=fts)
    idx.start()
    try:
        assert wait_for(lambda: len(fts) == 3)
    finally:
        idx.stop()
        fts.close()


def test_new_note_reflected_in_search(watcher, tmp_vault):
    tmp_vault.create_note("notes/watchme.md", "palabraindice unica del watcher")
    found = wait_for(lambda: watcher.fts.search("palabraindice"))
    assert found
    (hit,) = watcher.fts.search("palabraindice")
    assert hit.path == "notes/watchme.md"


def test_edited_note_reflected_in_search(watcher, tmp_vault):
    tmp_vault.append_to_note("notes/ideas.md", "otraclave nueva")
    found = wait_for(lambda: watcher.fts.search("otraclave"))
    assert found
    assert watcher.fts.search("otraclave")[0].path == "notes/ideas.md"


def test_deleted_note_disappears_from_index(watcher, tmp_vault):
    tmp_vault.delete_note("notes/ideas.md")
    gone = wait_for(lambda: len(watcher.fts) == 2)
    assert gone
    assert watcher.fts.search("pomodoro") == []


def test_non_md_changes_ignored(watcher, tmp_vault):
    (tmp_vault.root / "notas.txt").write_text("no es markdown")
    time.sleep(1.0)
    assert len(watcher.fts) == 3
    assert watcher.fts.search("markdown") == []


def test_stop_joins_thread(watcher):
    watcher.stop()
    assert watcher._thread is None


def test_start_is_idempotent(watcher):
    thread = watcher._thread
    watcher.start()
    assert watcher._thread is thread


def test_watcher_with_semantic_index(tmp_vault, tmp_path):
    fts = FtsIndex(tmp_vault, tmp_path / "fts.db")
    semantic = SemanticIndex(tmp_vault, tmp_path / "index.db")
    idx = VaultWatcher(tmp_vault, fts=fts, semantic=semantic, debounce_ms=100)
    idx.start()
    try:
        tmp_vault.create_note("notes/sem.md", "texto sobre astronomia y telescopios")
        reflected = wait_for(
            lambda: any(h.path == "notes/sem.md" for h in semantic.search("telescopios"))
        )
        assert reflected
        assert len(semantic) >= 4
    finally:
        idx.stop()
        fts.close()
        semantic.close()


def test_watcher_without_indexes(tmp_vault):
    idx = VaultWatcher(tmp_vault)
    idx.start()
    try:
        ok = wait_for(lambda: idx.reindex_count >= 1)
        assert ok
    finally:
        idx.stop()
