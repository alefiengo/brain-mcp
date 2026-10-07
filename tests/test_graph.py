"""Graph (backlinks, tags) and daily note tests."""

import pytest

from brain_mcp.daily import daily_note_path, daily_summary
from brain_mcp.graph import collect_tags, extract_tasks, find_backlinks
from brain_mcp.vault import VaultError

# -- backlinks ----------------------------------------------------------------


def test_backlinks_wikilink(fixture_vault):
    # project.md contains [[ideas]] → ideas must have project as a backlink
    assert find_backlinks(fixture_vault, "notes/ideas.md") != []
    assert any("notes/project.md" in b for b in find_backlinks(fixture_vault, "notes/ideas.md"))


def test_backlinks_empty_for_orphan(fixture_vault):
    assert find_backlinks(fixture_vault, "notes/project.md") == []


def test_backlinks_by_basename(fixture_vault):
    assert find_backlinks(fixture_vault, "ideas.md") != []


def test_backlinks_nonexistent_note(fixture_vault):
    assert find_backlinks(fixture_vault, "notes/does-not-exist.md") == []


def test_backlinks_markdown_link(tmp_vault):
    tmp_vault.create_note("notes/md-link.md", "See [ideas](ideas.md) here.")
    links = find_backlinks(tmp_vault, "notes/ideas.md")
    assert any("notes/md-link.md" in link for link in links)


def test_backlinks_includes_link_line(tmp_vault):
    tmp_vault.create_note("notes/with-link.md", "Look at [[ideas]] right now.")
    links = find_backlinks(tmp_vault, "notes/ideas.md")
    assert any("Look at [[ideas]]" in link for link in links)


def test_backlinks_ignores_self_links(tmp_vault):
    tmp_vault.create_note("notes/self.md", "link to [[self]] itself.")
    assert find_backlinks(tmp_vault, "notes/self.md") == []


# -- tags ---------------------------------------------------------------------


def test_collect_tags_counts(fixture_vault):
    tags = dict(collect_tags(fixture_vault))
    assert tags["ideas"] == 1
    assert tags["daily"] == 1


def test_collect_tags_aggregates(tmp_vault):
    tmp_vault.create_note("notes/a.md", "x", tags=["common", "a"])
    tmp_vault.create_note("notes/b.md", "x", tags=["common"])
    tags = dict(collect_tags(tmp_vault))
    assert tags["common"] == 2


def test_collect_tags_sorted_by_frequency(tmp_vault):
    tmp_vault.create_note("notes/a.md", "x", tags=["common", "a"])
    tmp_vault.create_note("notes/b.md", "x", tags=["common"])
    tags = collect_tags(tmp_vault)
    assert tags[0][0] == "common"


def test_collect_tags_no_tags(tmp_path):
    from brain_mcp.vault import Vault

    (tmp_path / "vault").mkdir()
    vault = Vault(tmp_path / "vault", backup_dir=tmp_path / ".brain")
    assert collect_tags(vault) == []


# -- tasks --------------------------------------------------------------------


def test_extract_tasks():
    content = "- [ ] pending\n- [x] done\n- [X] uppercase\nnot a task\n"
    tasks = extract_tasks(content)
    assert tasks == [(False, "pending"), (True, "done"), (True, "uppercase")]


def test_extract_tasks_empty():
    assert extract_tasks("text only\n") == []


# -- daily summary ------------------------------------------------------------


def test_daily_note_path():
    assert daily_note_path("2026-09-30") == "daily/2026-09-30.md"


def test_daily_summary_composes_note_and_tasks(fixture_vault):
    summary = daily_summary(fixture_vault, "2026-09-30")
    assert "# Daily 2026-09-30" in summary
    assert "Productive session" in summary
    assert "- [x] Review the brain-mcp plan" in summary
    assert "- [ ] Write vault tests" in summary
    assert "## Tasks for the day" in summary


def test_daily_summary_without_daily_note(fixture_vault):
    summary = daily_summary(fixture_vault, "2026-01-01")
    assert "no tasks recorded" in summary


def test_daily_summary_invalid_format(fixture_vault):
    with pytest.raises(VaultError, match="invalid date"):
        daily_summary(fixture_vault, "30-09-2026")


def test_daily_summary_invalid_date(fixture_vault):
    with pytest.raises(VaultError, match="invalid date"):
        daily_summary(fixture_vault, "2026-02-30")


def test_daily_summary_preserves_open_tasks(fixture_vault):
    summary = daily_summary(fixture_vault, "2026-09-30")
    assert summary.count("- [ ]") == 2  # in the body and the tasks section
