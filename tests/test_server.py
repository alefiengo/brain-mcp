"""Smoke test del scaffold: instancia de FastMCP y registro limpio."""

import pytest  # noqa: F401
from fastmcp import Client

from brain_mcp import server
from brain_mcp.cli import main
from brain_mcp.server import mcp


async def test_server_instance():
    assert mcp.name == "brain"


EXPECTED_TOOLS = {
    "search",
    "read_note",
    "create_note",
    "update_note",
    "list_recent",
    "get_backlinks",
    "get_tags",
    "daily_summary",
}


async def test_crud_tools_registered():
    async with Client(mcp) as client:
        names = {t.name for t in await client.list_tools()}
        assert names >= EXPECTED_TOOLS


async def test_status_resource_via_client():
    async with Client(mcp) as client:
        result = await client.read_resource("brain://status")
        assert "brain-mcp" in result[0].text


def test_main_runs_stdio(monkeypatch, tmp_path):
    called = {}

    def fake_run(self, **kwargs):
        called["transport"] = kwargs.get("transport", "stdio")

    monkeypatch.setattr(type(server.mcp), "run", fake_run)
    monkeypatch.setenv("VAULT_PATH", str(tmp_path / "vault"))
    monkeypatch.setenv("BRAIN_INDEX_DIR", str(tmp_path / "idx"))
    monkeypatch.setattr("sys.argv", ["brain-mcp"])
    (tmp_path / "vault").mkdir()
    main()
    assert called["transport"] == "stdio"
