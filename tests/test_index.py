"""FTS5 index tests against the fixture vault."""

import pytest

from brain_mcp.index import FtsIndex


@pytest.fixture
def index(tmp_vault, tmp_path) -> FtsIndex:
    idx = FtsIndex(tmp_vault, tmp_path / ".brain" / "fts.db")
    idx.reindex()
    yield idx
    idx.close()


def test_reindex_indexes_all_notes(index):
    assert len(index) == 3


def test_search_by_content(index):
    hits = index.search("pomodoro")
    assert [h.path for h in hits] == ["notes/ideas.md"]


def test_search_by_title(index):
    hits = index.search("project")
    assert any(h.path == "notes/project.md" for h in hits)


def test_search_by_tag(index):
    hits = index.search("mcp")
    assert any(h.path == "notes/project.md" for h in hits)


def test_search_snippet_contains_term(index):
    (hit,) = index.search("pomodoro")
    assert "pomodoro" in hit.snippet.lower()


def test_search_snippet_marks_truncation(index):
    (hit,) = index.search("personal")
    assert hit.snippet.startswith("…") or hit.snippet.endswith("…") or hit.snippet == ""


def test_search_empty_query(index):
    assert index.search("   ") == []


def test_search_syntax_chars_do_not_crash(index):
    hits = index.search('project brain (does not exist) "QUOTED"')
    assert isinstance(hits, list)


def test_search_respects_limit(index, tmp_vault):
    for i in range(15):
        tmp_vault.create_note(f"notes/gen{i}.md", f"common body {i}", tags=["gen"])
    index.reindex()
    assert len(index.search("common", limit=5)) == 5


def test_reindex_incremental_skips_unchanged(index, tmp_vault):
    assert index.reindex(incremental=True) == 0
    tmp_vault.create_note("notes/new.md", "fresh content")
    assert index.reindex(incremental=True) == 1
    assert any(h.path == "notes/new.md" for h in index.search("fresh"))


def test_reindex_reflects_edits(index, tmp_vault):
    tmp_vault.append_to_note("notes/ideas.md", "unique keyword")
    index.reindex(incremental=True)
    (hit,) = index.search("keyword")
    assert hit.path == "notes/ideas.md"


def test_reindex_removes_deleted_notes(index, tmp_vault):
    tmp_vault.delete_note("notes/ideas.md")
    index.reindex(incremental=True)
    assert len(index) == 2
    assert index.search("pomodoro") == []


def test_search_scores_are_finite(index):
    for hit in index.search("brain"):
        assert hit.score <= 0  # bm25 returns negative values (lower = better)


def test_incremental_detects_content_with_same_mtime(index, tmp_vault):
    # An editor or sync tool can preserve mtime; the digest must detect the change.
    mtime = (tmp_vault.root / "notes/ideas.md").stat().st_mtime
    assert index.reindex(incremental=True) == 0
    tmp_vault.append_to_note("notes/ideas.md", "change")
    import os

    os.utime(tmp_vault.root / "notes/ideas.md", (mtime, mtime))
    assert index.reindex(incremental=True) == 1
    assert index.search("change")
    # Changing only the timestamp does not require reindexing the same content.
    os.utime(tmp_vault.root / "notes/ideas.md", (mtime + 10, mtime + 10))
    assert index.reindex(incremental=True) == 0
