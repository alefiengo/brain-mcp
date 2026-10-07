# Instrucciones para colaboradores y agentes

Lee [CONTRIBUTING.md](CONTRIBUTING.md) y la [arquitectura](docs/arquitectura.md)
antes de modificar el servidor. Mantén los cambios enfocados y explica cualquier
modificación del contrato público en el pull request.

## Reglas

- El vault es la única fuente de verdad. Índices y backups son locales, fuera
  del vault y del código instalado. Nunca publiques datos de un vault personal.
- Toda ruta de nota debe resolverse y validarse dentro del vault; rechaza traversal.
- Conserva frontmatter válido y las claves existentes. Las escrituras destructivas
  requieren backup exacto y las revisiones obsoletas deben rechazarse.
- Expón errores semánticos mediante `ToolError` útil. Los docstrings de herramientas
  y recursos son parte del contrato MCP y están dirigidos al agente consumidor.
- Prueba únicamente con vaults sintéticos; copia fixtures a temporales para escribir.
- Mantén el stack actual: FastMCP stdio, PyYAML, SQLite FTS5, fastembed, sqlite-vec,
  watchfiles, uv, Ruff y pytest. Justifica los cambios de dependencias y arquitectura.
- Antes de cerrar cambios ejecuta `uv run --locked ruff check`,
  `uv run --locked ruff format --check` y `uv run --locked pytest`.
  La cobertura mínima es 90%. Usa `uv build` si cambia la distribución.
- No avances con tests en rojo ni registres logs, índices, backups o credenciales.
  Describe la validación y cualquier limitación pendiente de manera explícita.
