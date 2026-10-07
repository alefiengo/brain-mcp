"""Tests de la capa de vault: seguridad de rutas y CRUD con frontmatter."""

from datetime import date

import pytest

from brain_mcp.vault import (
    NoteAlreadyExistsError,
    NoteNotFoundError,
    PathTraversalError,
    Vault,
    VaultError,
    parse_frontmatter,
)

# -- seguridad de rutas -------------------------------------------------------


def test_resolve_rejects_traversal(tmp_vault):
    with pytest.raises(PathTraversalError):
        tmp_vault.resolve("../fuera.md")


def test_resolve_rejects_absolute_escape(tmp_vault):
    with pytest.raises(PathTraversalError):
        tmp_vault.resolve("/etc/passwd")


def test_resolve_rejects_nested_traversal(tmp_vault):
    with pytest.raises(PathTraversalError):
        tmp_vault.resolve("notes/../../secret.md")


def test_resolve_rejects_vault_error_for_missing_root(tmp_path):
    with pytest.raises(VaultError):
        Vault(tmp_path / "no-existe")


def test_resolve_accepts_valid_path(tmp_vault):
    assert tmp_vault.resolve("notes/ideas.md").name == "ideas.md"


def test_resolve_accepts_root_itself(tmp_vault):
    assert tmp_vault.resolve("") == tmp_vault.root


# -- lectura ------------------------------------------------------------------


def test_list_notes(fixture_vault):
    notes = fixture_vault.list_notes()
    assert notes == ["daily/2026-09-30.md", "notes/ideas.md", "notes/proyecto.md"]


def test_read_note_parses_frontmatter(fixture_vault):
    note = fixture_vault.read_note("notes/ideas.md")
    assert note.title == "Ideas sueltas"
    assert note.tags == ["ideas", "brain"]
    assert note.frontmatter["created"]
    assert "MCP server" in note.content
    assert note.content.startswith("## Productividad") or "pomodoro" in note.content


def test_read_note_without_frontmatter(tmp_vault):
    (tmp_vault.root / "note.md").write_text("solo cuerpo\n")
    note = tmp_vault.read_note("note.md")
    assert note.frontmatter == {}
    assert note.content == "solo cuerpo\n"


def test_read_note_invalid_frontmatter(tmp_vault):
    (tmp_vault.root / "bad.md").write_text("---\n: : : mal\n---\ncuerpo\n")
    note = tmp_vault.read_note("bad.md")
    assert note.frontmatter == {}
    assert "mal" in note.content


def test_read_note_not_found(fixture_vault):
    with pytest.raises(NoteNotFoundError, match="nota no encontrada"):
        fixture_vault.read_note("notes/inexistente.md")


def test_read_note_rejects_traversal(fixture_vault):
    with pytest.raises(PathTraversalError):
        fixture_vault.read_note("../x.md")


# -- roundtrip CRUD -----------------------------------------------------------


def test_create_read_update_delete_roundtrip(tmp_vault):
    created = tmp_vault.create_note("notes/nueva.md", "contenido inicial\n", tags=["test", "crud"])
    assert created.title == "nueva"
    assert created.tags == ["test", "crud"]
    assert created.frontmatter["created"]
    assert created.frontmatter["updated"]
    assert "contenido inicial" in created.content

    read = tmp_vault.read_note("notes/nueva.md")
    assert read.content == created.content

    appended = tmp_vault.append_to_note("notes/nueva.md", "línea extra")
    assert "línea extra" in appended.content
    assert "contenido inicial" in appended.content
    assert appended.frontmatter["created"] == created.frontmatter["created"]

    updated = tmp_vault.update_section("notes/nueva.md", "Sección", "texto nuevo")
    assert "## Sección" in updated.content
    assert "texto nuevo" in updated.content

    tmp_vault.delete_note("notes/nueva.md")
    with pytest.raises(NoteNotFoundError):
        tmp_vault.read_note("notes/nueva.md")


def test_create_note_rejects_existing(tmp_vault):
    with pytest.raises(NoteAlreadyExistsError):
        tmp_vault.create_note("notes/ideas.md", "dup")


def test_create_note_keeps_existing_frontmatter(tmp_vault):
    note = tmp_vault.create_note(
        "notes/con-fm.md",
        "---\ntitle: Mi título\ncreated: 2020-01-01\ntags:\n  - pre\n---\ncuerpo\n",
    )
    assert note.title == "Mi título"
    assert note.frontmatter["created"] == date(2020, 1, 1)
    assert note.tags == ["pre"]


def test_create_note_rejects_traversal(tmp_vault):
    with pytest.raises(PathTraversalError):
        tmp_vault.create_note("../escape.md", "x")


def test_create_note_in_new_subfolder(tmp_vault):
    note = tmp_vault.create_note("sub/dir/nueva.md", "cuerpo", title="Custom")
    assert note.title == "Custom"
    assert note.path == "sub/dir/nueva.md"


def test_delete_note_not_found(tmp_vault):
    with pytest.raises(NoteNotFoundError):
        tmp_vault.delete_note("no/existe.md")


def test_delete_note_rejects_traversal(tmp_vault):
    with pytest.raises(PathTraversalError):
        tmp_vault.delete_note("../x.md")


# -- update y backup ----------------------------------------------------------


def test_update_replaces_existing_section(tmp_vault):
    updated = tmp_vault.update_section("notes/ideas.md", "Productividad", "nuevo texto")
    assert "nuevo texto" in updated.content
    assert "pomodoro" not in updated.content
    assert "## Side projects" in updated.content  # sección siguiente intacta


def test_update_missing_section_appends(tmp_vault):
    updated = tmp_vault.update_section("notes/ideas.md", "Nueva sección", "hola")
    assert updated.content.rstrip().endswith("hola")
    assert "## Nueva sección" in updated.content


def test_update_preserves_frontmatter(tmp_vault):
    before = tmp_vault.read_note("notes/ideas.md")
    updated = tmp_vault.update_section("notes/ideas.md", "Productividad", "x")
    assert updated.frontmatter["title"] == before.frontmatter["title"]
    assert updated.frontmatter["created"] == before.frontmatter["created"]
    assert updated.tags == before.tags


def test_update_sets_updated_timestamp(tmp_vault):
    before = tmp_vault.read_note("notes/ideas.md")
    updated = tmp_vault.update_section("notes/ideas.md", "Productividad", "x")
    assert updated.frontmatter["updated"] != before.frontmatter["updated"]


def test_backup_created_on_section_overwrite(tmp_vault):
    tmp_vault.update_section("notes/ideas.md", "Productividad", "reemplazo")
    backups = list(tmp_vault.backup_dir.glob("ideas.*.md"))
    assert len(backups) == 1
    text = backups[0].read_text()
    assert "pomodoro" in text  # el contenido original quedó guardado


def test_backup_not_created_on_append(tmp_vault):
    tmp_vault.append_to_note("notes/ideas.md", "más texto")
    assert list(tmp_vault.backup_dir.glob("*.md")) == []


# -- helpers de frontmatter ---------------------------------------------------


def test_parse_frontmatter_no_frontmatter():
    meta, content = parse_frontmatter("hola\n")
    assert meta == {}
    assert content == "hola\n"


def test_dump_frontmatter_roundtrip():
    from brain_mcp.vault import dump_frontmatter

    text = dump_frontmatter({"title": "T", "tags": ["a"]}, "cuerpo\n")
    meta, content = parse_frontmatter(text)
    assert meta == {"title": "T", "tags": ["a"]}
    assert content == "cuerpo\n"


def test_append_to_note_empty_content(tmp_vault):
    tmp_vault.create_note("notes/vacia.md", "")
    note = tmp_vault.append_to_note("notes/vacia.md", "primer contenido")
    assert "primer contenido" in note.content
