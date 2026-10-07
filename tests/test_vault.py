"""Vault layer tests: path security and CRUD with frontmatter."""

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

# -- path security -------------------------------------------------------


def test_resolve_rejects_traversal(tmp_vault):
    with pytest.raises(PathTraversalError):
        tmp_vault.resolve("../outside.md")


def test_resolve_rejects_absolute_escape(tmp_vault):
    with pytest.raises(PathTraversalError):
        tmp_vault.resolve("/etc/passwd")


def test_resolve_rejects_nested_traversal(tmp_vault):
    with pytest.raises(PathTraversalError):
        tmp_vault.resolve("notes/../../secret.md")


def test_resolve_rejects_vault_error_for_missing_root(tmp_path):
    with pytest.raises(VaultError):
        Vault(tmp_path / "does-not-exist")


def test_resolve_accepts_valid_path(tmp_vault):
    assert tmp_vault.resolve("notes/ideas.md").name == "ideas.md"


def test_resolve_accepts_root_itself(tmp_vault):
    assert tmp_vault.resolve("") == tmp_vault.root


# -- reading ------------------------------------------------------------------


def test_list_notes(fixture_vault):
    notes = fixture_vault.list_notes()
    assert notes == ["daily/2026-09-30.md", "notes/ideas.md", "notes/project.md"]


def test_read_note_parses_frontmatter(fixture_vault):
    note = fixture_vault.read_note("notes/ideas.md")
    assert note.title == "Loose ideas"
    assert note.tags == ["ideas", "brain"]
    assert note.frontmatter["created"]
    assert "MCP server" in note.content
    assert note.content.startswith("## Productivity") or "pomodoro" in note.content


def test_read_note_without_frontmatter(tmp_vault):
    (tmp_vault.root / "note.md").write_text("body only\n")
    note = tmp_vault.read_note("note.md")
    assert note.frontmatter == {}
    assert note.content == "body only\n"


def test_read_note_invalid_frontmatter(tmp_vault):
    (tmp_vault.root / "bad.md").write_text("---\n: : : invalid\n---\nbody\n")
    note = tmp_vault.read_note("bad.md")
    assert note.frontmatter == {}
    assert "invalid" in note.content


def test_read_note_not_found(fixture_vault):
    with pytest.raises(NoteNotFoundError, match="note not found"):
        fixture_vault.read_note("notes/nonexistent.md")


def test_read_note_rejects_traversal(fixture_vault):
    with pytest.raises(PathTraversalError):
        fixture_vault.read_note("../x.md")


# -- roundtrip CRUD -----------------------------------------------------------


def test_create_read_update_delete_roundtrip(tmp_vault):
    created = tmp_vault.create_note("notes/new.md", "initial content\n", tags=["test", "crud"])
    assert created.title == "new"
    assert created.tags == ["test", "crud"]
    assert created.frontmatter["created"]
    assert created.frontmatter["updated"]
    assert "initial content" in created.content

    read = tmp_vault.read_note("notes/new.md")
    assert read.content == created.content

    appended = tmp_vault.append_to_note("notes/new.md", "extra line")
    assert "extra line" in appended.content
    assert "initial content" in appended.content
    assert appended.frontmatter["created"] == created.frontmatter["created"]

    updated = tmp_vault.update_section("notes/new.md", "Section", "new text")
    assert "## Section" in updated.content
    assert "new text" in updated.content

    tmp_vault.delete_note("notes/new.md")
    with pytest.raises(NoteNotFoundError):
        tmp_vault.read_note("notes/new.md")


def test_create_note_rejects_existing(tmp_vault):
    with pytest.raises(NoteAlreadyExistsError):
        tmp_vault.create_note("notes/ideas.md", "dup")


def test_create_note_keeps_existing_frontmatter(tmp_vault):
    note = tmp_vault.create_note(
        "notes/with-fm.md",
        "---\ntitle: My title\ncreated: 2020-01-01\ntags:\n  - pre\n---\nbody\n",
    )
    assert note.title == "My title"
    assert note.frontmatter["created"] == date(2020, 1, 1)
    assert note.tags == ["pre"]


def test_create_note_rejects_traversal(tmp_vault):
    with pytest.raises(PathTraversalError):
        tmp_vault.create_note("../escape.md", "x")


def test_create_note_in_new_subfolder(tmp_vault):
    note = tmp_vault.create_note("sub/dir/new.md", "body", title="Custom")
    assert note.title == "Custom"
    assert note.path == "sub/dir/new.md"


def test_delete_note_not_found(tmp_vault):
    with pytest.raises(NoteNotFoundError):
        tmp_vault.delete_note("not/found.md")


def test_delete_note_rejects_traversal(tmp_vault):
    with pytest.raises(PathTraversalError):
        tmp_vault.delete_note("../x.md")


# -- update and backup ----------------------------------------------------------


def test_update_replaces_existing_section(tmp_vault):
    updated = tmp_vault.update_section("notes/ideas.md", "Productivity", "new text")
    assert "new text" in updated.content
    assert "pomodoro" not in updated.content
    assert "## Side projects" in updated.content  # next section remains intact


def test_update_missing_section_appends(tmp_vault):
    updated = tmp_vault.update_section("notes/ideas.md", "New section", "hello")
    assert updated.content.rstrip().endswith("hello")
    assert "## New section" in updated.content


def test_update_preserves_frontmatter(tmp_vault):
    before = tmp_vault.read_note("notes/ideas.md")
    updated = tmp_vault.update_section("notes/ideas.md", "Productivity", "x")
    assert updated.frontmatter["title"] == before.frontmatter["title"]
    assert updated.frontmatter["created"] == before.frontmatter["created"]
    assert updated.tags == before.tags


def test_update_sets_updated_timestamp(tmp_vault):
    before = tmp_vault.read_note("notes/ideas.md")
    updated = tmp_vault.update_section("notes/ideas.md", "Productivity", "x")
    assert updated.frontmatter["updated"] != before.frontmatter["updated"]


def test_backup_created_on_section_overwrite(tmp_vault):
    tmp_vault.update_section("notes/ideas.md", "Productivity", "replacement")
    backups = list(tmp_vault.backup_dir.glob("ideas.*.md"))
    assert len(backups) == 1
    text = backups[0].read_text()
    assert "pomodoro" in text  # the original content was saved


def test_backup_not_created_on_append(tmp_vault):
    tmp_vault.append_to_note("notes/ideas.md", "more text")
    assert list(tmp_vault.backup_dir.glob("*.md")) == []


# -- frontmatter helpers ---------------------------------------------------


def test_parse_frontmatter_no_frontmatter():
    meta, content = parse_frontmatter("hello\n")
    assert meta == {}
    assert content == "hello\n"


def test_dump_frontmatter_roundtrip():
    from brain_mcp.vault import dump_frontmatter

    text = dump_frontmatter({"title": "T", "tags": ["a"]}, "body\n")
    meta, content = parse_frontmatter(text)
    assert meta == {"title": "T", "tags": ["a"]}
    assert content == "body\n"


def test_append_to_note_empty_content(tmp_vault):
    tmp_vault.create_note("notes/empty.md", "")
    note = tmp_vault.append_to_note("notes/empty.md", "first content")
    assert "first content" in note.content
