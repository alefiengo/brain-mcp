"""Factory for local MCP servers with instance-specific dependencies."""

from fastmcp import FastMCP

from brain_mcp import tools
from brain_mcp.runtime import BrainRuntime


def create_server(runtime: BrainRuntime | None = None) -> FastMCP:
    runtime = runtime if runtime is not None else tools._default_runtime
    server = FastMCP("brain")
    tools.register(server, runtime)

    @server.resource("brain://status")
    def status() -> str:
        """Active project and vault path, indexes, semantic search, and watcher.

        Read before writing to confirm the session's destination.
        """
        return runtime.status()

    return server


# Compatibility for existing in-memory clients; the CLI uses create_server.
mcp = create_server()
