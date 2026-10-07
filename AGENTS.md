# Instructions for contributors and agents

Read [CONTRIBUTING.md](CONTRIBUTING.md) and the [architecture](docs/architecture.md)
before modifying the server. Keep changes focused and explain any changes to
the public contract in the pull request.

## Rules

- The vault is the only source of truth. Indexes and backups are local, outside
  the vault and the installed code. Never publish personal vault data.
- Every note path must be resolved and validated within the vault; reject traversal.
- Preserve valid frontmatter and existing keys. Destructive writes require an
  exact backup, and stale revisions must be rejected.
- Expose semantic errors through useful `ToolError` messages. Tool and resource
  docstrings are part of the MCP contract and address the consuming agent.
- Test only with synthetic vaults; copy fixtures to temporary directories for writes.
- Keep the current stack: FastMCP stdio, PyYAML, SQLite FTS5, fastembed, sqlite-vec,
  watchfiles, uv, Ruff, and pytest. Justify dependency and architecture changes.
- Before completing changes, run `uv run --locked ruff check`,
  `uv run --locked ruff format --check`, and `uv run --locked pytest`.
  Minimum coverage is 90%. Use `uv build` if the distribution changes.
- Do not proceed with failing tests or commit logs, indexes, backups, or credentials.
  Explicitly describe validation and any remaining limitations.
