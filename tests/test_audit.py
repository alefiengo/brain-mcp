"""Regresiones de los nueve hallazgos de la auditoría."""

import os
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from fastmcp.exceptions import ToolError

from brain_mcp import tools
from brain_mcp.graph import _canonical, collect_tags, find_backlinks
from brain_mcp.index import FtsIndex
from brain_mcp.semantic import SemanticIndex
from brain_mcp.vault import Vault, dump_frontmatter, parse_frontmatter
from brain_mcp.watcher import VaultWatcher


@pytest.fixture(params=[FtsIndex, SemanticIndex], ids=["fts", "semantic"])
def index_class(request, monkeypatch):
    def embed(self, texts):
        vectors = []
        for text in texts:
            vector = np.zeros(384, dtype=np.float32)
            vector[1 if "nuevo" in text else 0] = 1
            vectors.append(vector.tobytes())
        return vectors

    monkeypatch.setattr(SemanticIndex, "_embed", embed)
    return request.param


@pytest.mark.parametrize("boundary", ["# Otro capítulo", "## Otra sección"])
def test_section_stops_at_same_or_higher_heading(tmp_vault, boundary):
    tmp_vault.create_note("section.md", f"## A\nviejo\n### Hijo\nborrar\n{boundary}\nconservar\n")
    note = tmp_vault.update_section("section.md", "A", "nuevo")
    assert note.content == f"## A\nnuevo\n\n{boundary}\nconservar\n"
    assert "viejo" in next(tmp_vault.backup_dir.glob("section.*.md")).read_text()


@pytest.mark.parametrize(
    "body", ["\n    codigo\n", "    codigo\n", "\n\n\tcodigo\n", "", "---texto\n"]
)
def test_frontmatter_preserves_body_whitespace(tmp_vault, body):
    text = dump_frontmatter({"title": "Test"}, body)
    assert parse_frontmatter(text)[1] == body
    tmp_vault.create_note("whitespace.md", text)
    assert tmp_vault.read_note("whitespace.md").content == body
    assert tmp_vault.append_to_note("whitespace.md", "más").content.startswith(body)


def test_frontmatter_crlf_and_delimiter_at_eof():
    assert parse_frontmatter("---\r\ntitle: T\r\n---\r\n\r\n    code\r\n")[1] == "\r\n    code\r\n"
    assert parse_frontmatter("---\ntitle: T\n---") == ({"title": "T"}, "")


@pytest.mark.parametrize(
    "tags, expected", [("brain", ["brain"]), ("brain, ideas", ["brain", "ideas"]), (None, [])]
)
def test_read_string_tags_are_normalized(tmp_vault, tags, expected):
    path = tmp_vault.root / "tags.md"
    path.write_text(dump_frontmatter({"title": "Tags", "tags": tags}, "cuerpo"))
    assert tmp_vault.read_note("tags.md").tags == expected
    frequencies = dict(collect_tags(tmp_vault))
    assert "b" not in frequencies
    for tag in expected:
        assert frequencies[tag] >= 1


def test_backlinks_distinguish_duplicate_names_and_keep_context(tmp_vault):
    tmp_vault.create_note("a/idea.md", "primera")
    tmp_vault.create_note("b/idea.md", "segunda")
    tmp_vault.create_note("links.md", "Ver [[b/idea#Sección|alias]].\nVer [primera](a/idea.md).")
    assert _canonical(tmp_vault, "b/idea.md") == "b/idea.md"
    assert _canonical(tmp_vault, "idea") is None
    assert _canonical(tmp_vault, "missing/idea") is None
    assert find_backlinks(tmp_vault, "a/idea.md") == ["links.md — Ver [primera](a/idea.md)."]
    assert find_backlinks(tmp_vault, "b/idea.md") == ["links.md — Ver [[b/idea#Sección|alias]]."]


def test_backlinks_resolve_local_and_vault_relative_links(tmp_vault):
    tmp_vault.create_note("a/idea.md", "primera")
    tmp_vault.create_note("b/idea.md", "segunda")
    tmp_vault.create_note("b/source.md", "[[idea]]\n[[a/idea]]\n[primera](../a/idea.md)")
    assert find_backlinks(tmp_vault, "b/idea.md") == ["b/source.md — [[idea]]"]
    assert find_backlinks(tmp_vault, "a/idea.md") == [
        "b/source.md — [[a/idea]]",
        "b/source.md — [primera](../a/idea.md)",
    ]


@pytest.mark.parametrize(
    "query", ['"', '""', '"pomodoro', 'pomodoro"', '"pomodoro"', "(pomodoro)", "C++"]
)
def test_fts_queries_with_punctuation_do_not_fail(tmp_vault, tmp_path, query):
    index = FtsIndex(tmp_vault, tmp_path / "fts.db")
    try:
        index.reindex()
        hits = index.search(query)
        if "pomodoro" in query:
            assert [hit.path for hit in hits] == ["notes/ideas.md"]
        else:
            assert hits == []
    finally:
        index.close()


def test_database_errors_are_exposed_as_tool_errors(tmp_vault, tmp_path):
    index = FtsIndex(tmp_vault, tmp_path / "fts.db")
    index.close()
    with pytest.raises(ToolError, match="error del índice"):
        tools._guard(index.search)("brain")


def test_index_operations_serialize_reindex_and_search(
    index_class, tmp_vault, tmp_path, monkeypatch
):
    index = index_class(tmp_vault, tmp_path / "index.db")
    entered = threading.Event()
    release = threading.Event()
    second_started = threading.Event()
    overlapping_read = threading.Event()
    search_started = threading.Event()
    original = tmp_vault.read_note

    def blocked_read(path):
        if entered.is_set() and not release.is_set():
            overlapping_read.set()
        entered.set()
        assert release.wait(5)
        return original(path)

    def second_reindex():
        second_started.set()
        return index.reindex()

    def search():
        search_started.set()
        return index.search("brain")

    monkeypatch.setattr(tmp_vault, "read_note", blocked_read)
    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            first = pool.submit(index.reindex)
            try:
                assert entered.wait(5)
                second = pool.submit(second_reindex)
                searching = pool.submit(search)
                assert second_started.wait(5) and search_started.wait(5)
                assert not overlapping_read.wait(0.1)
                assert not second.done() and not searching.done()
            finally:
                release.set()
            assert first.result(timeout=5) == 3
            assert second.result(timeout=5) == 0
            assert searching.result(timeout=5)
        assert len(index) == 3
        table = "notes" if index_class is FtsIndex else "embeddings"
        assert index._conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 3
    finally:
        index.close()


def test_index_invalidates_other_vault_with_matching_mtimes(index_class, tmp_vault, tmp_path):
    db = tmp_path / "index.db"
    first = index_class(tmp_vault, db)
    first.reindex()
    first.close()
    other_root = tmp_path / "other"
    shutil.copytree(tmp_vault.root, other_root)
    other = Vault(other_root, backup_dir=tmp_path / "backup-other")
    path = other_root / "notes/ideas.md"
    mtime = path.stat().st_mtime
    path.write_text(dump_frontmatter({"title": "Nuevo", "tags": []}, "nuevo contenido"))
    os.utime(path, (mtime, mtime))
    second = index_class(other, db)
    try:
        assert len(second) == 0
        assert second.reindex() == 3
        if index_class is FtsIndex:
            assert not second.search("pomodoro")
            assert second.search("nuevo")[0].path == "notes/ideas.md"
        else:
            assert second.search("nuevo")[0].path == "notes/ideas.md"
    finally:
        second.close()
    reopened = index_class(other, db)
    try:
        assert len(reopened) == 3
        assert reopened.reindex() == 0
    finally:
        reopened.close()


def test_legacy_index_without_vault_identity_is_rebuilt(index_class, tmp_vault, tmp_path):
    db = tmp_path / "index.db"
    index = index_class(tmp_vault, db)
    index.reindex()
    index._conn.execute("DROP TABLE vault_identity")
    if index_class is FtsIndex:
        index._conn.commit()
    index.close()
    index = index_class(tmp_vault, db)
    try:
        assert len(index) == 0
        assert index.reindex() == 3
    finally:
        index.close()


def test_configured_backup_directory_is_used(tmp_vault, tmp_path, monkeypatch):
    custom = tmp_path / "custom"
    monkeypatch.setenv("VAULT_PATH", str(tmp_vault.root))
    monkeypatch.setenv("BRAIN_INDEX_DIR", str(custom))
    tools.configure_from_env()
    try:
        vault = tools.get_vault()
        assert vault.backup_dir == custom / "backup"
        vault.update_section("notes/ideas.md", "Productividad", "nuevo")
        backup = next((custom / "backup").glob("ideas.*.md"))
        assert "pomodoro" in backup.read_text()
    finally:
        tools.set_vault(None)


def test_watcher_stops_without_file_events(tmp_vault):
    watcher = VaultWatcher(tmp_vault)
    watcher.start()
    thread = watcher._thread
    try:
        watcher.stop(timeout=2)
        assert not thread.is_alive()
        assert watcher._thread is None
    finally:
        watcher.stop()


def test_watcher_shutdown_retains_and_drains_active_reindex(tmp_vault, monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    watcher = VaultWatcher(tmp_vault, debounce_ms=100)
    watcher.start()
    thread = watcher._thread

    def blocked_reindex():
        entered.set()
        assert release.wait(5)

    monkeypatch.setattr(watcher, "reindex", blocked_reindex)
    try:
        # Un evento real activa la reindexación dentro del hilo que stop debe esperar.
        for i in range(20):
            (tmp_vault.root / "wake.md").write_text(str(i))
            if entered.wait(0.1):
                break
        assert entered.is_set()
        with pytest.raises(TimeoutError, match="re-indexación"):
            watcher.stop(timeout=0.01)
        assert watcher._thread is thread
        assert thread.is_alive()
        release.set()
        watcher.stop(timeout=2)
        assert not thread.is_alive()
        assert watcher._thread is None
    finally:
        release.set()
        watcher.stop()
