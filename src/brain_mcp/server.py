"""Fábrica de servidores MCP locales con dependencias por instancia."""

from fastmcp import FastMCP

from brain_mcp import tools
from brain_mcp.runtime import BrainRuntime


def create_server(runtime: BrainRuntime | None = None) -> FastMCP:
    runtime = runtime if runtime is not None else tools._default_runtime
    server = FastMCP("brain")
    tools.register(server, runtime)

    @server.resource("brain://status")
    def status() -> str:
        """Proyecto y ruta del vault activo, índices, semántica y watcher.

        Consultar antes de escribir para confirmar el destino de la sesión.
        """
        return runtime.status()

    return server


# Compatibilidad para clientes in-memory existentes; la CLI usa create_server.
mcp = create_server()
