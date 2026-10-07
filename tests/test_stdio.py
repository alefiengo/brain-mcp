"""Handshake y ciclo de vida del ejecutable real sobre un vault temporal."""

import sys

from fastmcp import Client
from fastmcp.client.transports import StdioTransport


async def test_stdio_executable_and_directory_reservation_are_reusable(tmp_vault, tmp_path):
    index_dir = tmp_path / "stdio-index"
    transport = StdioTransport(
        command=sys.executable,
        args=["-m", "brain_mcp.cli"],
        env={"VAULT_PATH": str(tmp_vault.root), "BRAIN_INDEX_DIR": str(index_dir)},
        keep_alive=False,
        log_file=tmp_path / "server.log",
    )
    async with Client(transport, timeout=20) as client:
        names = {tool.name for tool in await client.list_tools()}
        assert {"read_note", "search", "update_note"} <= names
        status = await client.read_resource("brain://status")
        assert "watcher=activo" in status[0].text
        assert "semántica=sin cargar" in status[0].text
        await client.call_tool(
            "create_note", {"path": "stdio.md", "content": "---\nextra: conservar\n---\ncuerpo"}
        )
        note = await client.call_tool("read_note", {"path": "stdio.md"})
        assert "extra: conservar" in note.data and "revision:" in note.data
    assert not (index_dir / "index.db").exists()
    # La salida del proceso libera la reserva y permite otra sesión real.
    async with Client(transport, timeout=20) as client:
        result = await client.call_tool("read_note", {"path": "stdio.md"})
        assert "cuerpo" in result.data
