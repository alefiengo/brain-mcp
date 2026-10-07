"""Tests de las tools MCP vía cliente in-memory contra el vault fixture."""

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from brain_mcp import tools
from brain_mcp.server import mcp


@pytest.fixture
async def client(tmp_vault, tmp_path):
    tools.set_vault(tmp_vault)
    from brain_mcp.index import FtsIndex
    from brain_mcp.semantic import SemanticIndex

    tools.set_index(FtsIndex(tmp_vault, tmp_path / ".brain" / "fts.db"))
    tools.set_semantic(SemanticIndex(tmp_vault, tmp_path / ".brain" / "index.db"))
    async with Client(mcp) as c:
        yield c
    tools.set_vault(None)
    tools.set_index(None)
    tools.set_semantic(None)


# -- search -------------------------------------------------------------------


async def test_search_by_content(client):
    out = await client.call_tool("search", {"query": "pomodoro"})
    assert "notes/ideas.md" in out.data


async def test_search_by_title_and_tags(client):
    out = await client.call_tool("search", {"query": "proyecto"})
    assert "notes/proyecto.md" in out.data
    out = await client.call_tool("search", {"query": "mcp"})
    assert "notes/proyecto.md" in out.data


async def test_search_case_insensitive(client):
    out = await client.call_tool("search", {"query": "POMODORO"})
    assert "notes/ideas.md" in out.data


async def test_search_no_results(client):
    out = await client.call_tool("search", {"query": "zzz-inexistente"})
    assert "sin resultados" in out.data


async def test_search_empty_query_raises(client):
    with pytest.raises(ToolError, match="no puede estar vacía"):
        await client.call_tool("search", {"query": "  "})


async def test_search_snippet_has_context(client):
    out = await client.call_tool("search", {"query": "pomodoro"})
    assert "\n  " in out.data  # línea de snippet bajo el hit


# -- read_note ----------------------------------------------------------------


async def test_read_note_ok(client):
    out = await client.call_tool("read_note", {"path": "notes/ideas.md"})
    assert "Ideas sueltas" in out.data
    assert "tags: ideas, brain" in out.data
    assert "MCP server" in out.data


async def test_read_note_missing(client):
    with pytest.raises(ToolError, match="nota no encontrada: notes/missing.md"):
        await client.call_tool("read_note", {"path": "notes/missing.md"})


async def test_read_note_traversal(client):
    with pytest.raises(ToolError, match="path traversal"):
        await client.call_tool("read_note", {"path": "../x.md"})


# -- create_note ----------------------------------------------------------------


async def test_create_note_ok(client):
    out = await client.call_tool(
        "create_note",
        {"path": "notes/nueva.md", "content": "cuerpo", "tags": ["t"]},
    )
    assert "nota creada: notes/nueva.md" in out.data
    out = await client.call_tool("read_note", {"path": "notes/nueva.md"})
    assert "cuerpo" in out.data


async def test_create_note_already_exists(client):
    with pytest.raises(ToolError, match="ya existe"):
        await client.call_tool("create_note", {"path": "notes/ideas.md", "content": "dup"})


# -- update_note ----------------------------------------------------------------


async def test_update_note_append(client):
    out = await client.call_tool("update_note", {"path": "notes/ideas.md", "text": "texto nuevo"})
    assert "nota actualizada" in out.data
    out = await client.call_tool("read_note", {"path": "notes/ideas.md"})
    assert "texto nuevo" in out.data


async def test_update_note_section(client):
    out = await client.call_tool(
        "update_note",
        {"path": "notes/ideas.md", "heading": "Productividad", "text": "reemplazo"},
    )
    assert "nota actualizada" in out.data
    out = await client.call_tool("read_note", {"path": "notes/ideas.md"})
    assert "reemplazo" in out.data
    assert "pomodoro" not in out.data


async def test_update_note_missing(client):
    with pytest.raises(ToolError, match="nota no encontrada"):
        await client.call_tool("update_note", {"path": "notes/missing.md", "text": "x"})


# -- list_recent ----------------------------------------------------------------


async def test_list_recent_ok(client):
    out = await client.call_tool("list_recent", {})
    lines = out.data.strip().split("\n")
    assert len(lines) == 3
    assert all(".md" in line for line in lines)


async def test_list_recent_limit(client):
    out = await client.call_tool("list_recent", {"limit": 1})
    assert len(out.data.strip().split("\n")) == 1


# -- grafo y daily -------------------------------------------------------------


async def test_get_backlinks_ok(client):
    out = await client.call_tool("get_backlinks", {"path": "notes/ideas.md"})
    assert "notes/proyecto.md" in out.data


async def test_get_backlinks_none(client):
    out = await client.call_tool("get_backlinks", {"path": "notes/proyecto.md"})
    assert "sin backlinks" in out.data


async def test_get_backlinks_missing_note(client):
    with pytest.raises(ToolError, match="nota no encontrada"):
        await client.call_tool("get_backlinks", {"path": "notes/missing.md"})


async def test_get_tags_ok(client):
    out = await client.call_tool("get_tags", {})
    assert "ideas: 1" in out.data
    assert "daily: 1" in out.data


async def test_daily_summary_ok(client):
    out = await client.call_tool("daily_summary", {"date": "2026-09-30"})
    assert "Revisar plan de brain-mcp" in out.data
    assert "## Tareas del día" in out.data


async def test_daily_summary_invalid_date(client):
    with pytest.raises(ToolError, match="fecha inválida"):
        await client.call_tool("daily_summary", {"date": "ayer"})


# -- configuración --------------------------------------------------------------


async def test_tools_without_vault_raise_tool_error():
    tools.set_vault(None)
    async with Client(mcp) as client:
        with pytest.raises(ToolError, match="VAULT_PATH"):
            await client.call_tool("read_note", {"path": "notes/ideas.md"})


def test_configure_from_env_missing_raises(tmp_path, monkeypatch):
    monkeypatch.delenv("VAULT_PATH", raising=False)
    with pytest.raises(Exception, match="VAULT_PATH"):
        tools.configure_from_env()


def test_configure_from_env_ok(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_PATH", str(tmp_path))
    tools.configure_from_env()
    try:
        assert tools.get_vault().root == tmp_path.resolve()
    finally:
        tools.set_vault(None)


def test_index_dir_default(monkeypatch):
    monkeypatch.delenv("BRAIN_INDEX_DIR", raising=False)
    assert tools.index_dir().name == ".brain"


def test_index_dir_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("BRAIN_INDEX_DIR", str(tmp_path / "custom"))
    assert tools.index_dir() == tmp_path / "custom"


def test_get_index_lazy_creation(tmp_vault, tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_INDEX_DIR", str(tmp_path / "idx"))
    tools.set_vault(tmp_vault)
    tools.set_index(None)
    try:
        index = tools.get_index()
        assert index.db_path == tmp_path / "idx" / "fts.db"
        assert index.vault is tmp_vault
    finally:
        tools.set_index(None)


def test_get_semantic_lazy_creation(tmp_vault, tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_INDEX_DIR", str(tmp_path / "idx"))
    tools.set_vault(tmp_vault)
    tools.set_semantic(None)
    try:
        semantic = tools.get_semantic()
        assert semantic.db_path == tmp_path / "idx" / "index.db"
    finally:
        tools.set_semantic(None)


async def test_search_rebuilds_index_for_other_vault(tmp_path):
    from brain_mcp.index import FtsIndex
    from brain_mcp.semantic import SemanticIndex
    from brain_mcp.vault import Vault

    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    vault_a = Vault(tmp_path / "a", backup_dir=tmp_path / "bka")
    vault_a.create_note("notes/otra.md", "contenido del vault a")
    vault_b = Vault(tmp_path / "b", backup_dir=tmp_path / "bkb")
    vault_b.create_note("notes/otra.md", "contenido del vault b")

    tools.set_vault(vault_a)
    tools.set_index(FtsIndex(vault_a, tmp_path / "idxa" / "fts.db"))
    tools.set_semantic(SemanticIndex(vault_a, tmp_path / "idxa" / "index.db"))
    try:
        tools.set_vault(vault_b)
        async with Client(mcp) as client:
            out = await client.call_tool("search", {"query": "vault b"})
            assert "notes/otra.md" in out.data
            assert "contenido del" in out.data  # snippet del vault b, no del a
    finally:
        tools.set_vault(None)
        tools.set_index(None)
        tools.set_semantic(None)


def test_note_as_text_full(tmp_vault):
    note = tmp_vault.read_note("notes/proyecto.md")
    text = tools._note_as_text(note)
    assert text.startswith("# Proyecto Brain")
    assert "created:" in text
    assert "FastMCP" in text
