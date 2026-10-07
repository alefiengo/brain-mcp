"""Tests de grafo (backlinks, tags) y daily notes."""

import pytest

from brain_mcp.daily import daily_note_path, daily_summary
from brain_mcp.graph import collect_tags, extract_tasks, find_backlinks
from brain_mcp.vault import VaultError

# -- backlinks ----------------------------------------------------------------


def test_backlinks_wikilink(fixture_vault):
    # proyecto.md contiene [[ideas]] → ideas debe tener a proyecto como backlink
    assert find_backlinks(fixture_vault, "notes/ideas.md") != []
    assert any("notes/proyecto.md" in b for b in find_backlinks(fixture_vault, "notes/ideas.md"))


def test_backlinks_empty_for_orphan(fixture_vault):
    assert find_backlinks(fixture_vault, "notes/proyecto.md") == []


def test_backlinks_by_basename(fixture_vault):
    assert find_backlinks(fixture_vault, "ideas.md") != []


def test_backlinks_nonexistent_note(fixture_vault):
    assert find_backlinks(fixture_vault, "notes/no-existe.md") == []


def test_backlinks_markdown_link(tmp_vault):
    tmp_vault.create_note("notes/md-link.md", "Ver [ideas](ideas.md) acá.")
    links = find_backlinks(tmp_vault, "notes/ideas.md")
    assert any("notes/md-link.md" in link for link in links)


def test_backlinks_includes_link_line(tmp_vault):
    tmp_vault.create_note("notes/con-link.md", "Mira [[ideas]] ya mismo.")
    links = find_backlinks(tmp_vault, "notes/ideas.md")
    assert any("Mira [[ideas]]" in link for link in links)


def test_backlinks_ignores_self_links(tmp_vault):
    tmp_vault.create_note("notes/auto.md", "link a [[auto]] mismo.")
    assert find_backlinks(tmp_vault, "notes/auto.md") == []


# -- tags ---------------------------------------------------------------------


def test_collect_tags_counts(fixture_vault):
    tags = dict(collect_tags(fixture_vault))
    assert tags["ideas"] == 1
    assert tags["daily"] == 1


def test_collect_tags_aggregates(tmp_vault):
    tmp_vault.create_note("notes/a.md", "x", tags=["común", "a"])
    tmp_vault.create_note("notes/b.md", "x", tags=["común"])
    tags = dict(collect_tags(tmp_vault))
    assert tags["común"] == 2


def test_collect_tags_sorted_by_frequency(tmp_vault):
    tmp_vault.create_note("notes/a.md", "x", tags=["común", "a"])
    tmp_vault.create_note("notes/b.md", "x", tags=["común"])
    tags = collect_tags(tmp_vault)
    assert tags[0][0] == "común"


def test_collect_tags_no_tags(tmp_path):
    from brain_mcp.vault import Vault

    (tmp_path / "vault").mkdir()
    vault = Vault(tmp_path / "vault", backup_dir=tmp_path / ".brain")
    assert collect_tags(vault) == []


# -- tasks --------------------------------------------------------------------


def test_extract_tasks():
    content = "- [ ] pendiente\n- [x] hecha\n- [X] mayúscula\nno tarea\n"
    tasks = extract_tasks(content)
    assert tasks == [(False, "pendiente"), (True, "hecha"), (True, "mayúscula")]


def test_extract_tasks_empty():
    assert extract_tasks("solo texto\n") == []


# -- daily summary ------------------------------------------------------------


def test_daily_note_path():
    assert daily_note_path("2026-09-30") == "daily/2026-09-30.md"


def test_daily_summary_composes_note_and_tasks(fixture_vault):
    summary = daily_summary(fixture_vault, "2026-09-30")
    assert "# Daily 2026-09-30" in summary
    assert "Sesión productiva" in summary
    assert "- [x] Revisar plan de brain-mcp" in summary
    assert "- [ ] Escribir tests del vault" in summary
    assert "## Tareas del día" in summary


def test_daily_summary_without_daily_note(fixture_vault):
    summary = daily_summary(fixture_vault, "2026-01-01")
    assert "sin tareas registradas" in summary


def test_daily_summary_invalid_format(fixture_vault):
    with pytest.raises(VaultError, match="fecha inválida"):
        daily_summary(fixture_vault, "30-09-2026")


def test_daily_summary_invalid_date(fixture_vault):
    with pytest.raises(VaultError, match="fecha inválida"):
        daily_summary(fixture_vault, "2026-02-30")


def test_daily_summary_preserves_open_tasks(fixture_vault):
    summary = daily_summary(fixture_vault, "2026-09-30")
    assert summary.count("- [ ]") == 2  # en el cuerpo y en la sección de tareas
