# Architecture and contract

brain-mcp is a local MCP server backed by an Obsidian-compatible Markdown vault.
It uses stdio transport and does not expose an HTTP service. Each process manages
a single vault, explicitly selected before opening resources.

## Components

| Module | Responsibility |
| --- | --- |
| `cli.py`, `config.py` | Entry point, validation, and project/vault selection. |
| `server.py`, `tools.py` | MCP registration, status resource, and tools. |
| `runtime.py` | Per-instance resources, index lease, and shutdown. |
| `vault.py` | Paths, frontmatter, reads, and writes with backups. |
| `index.py`, `semantic.py`, `index_state.py` | FTS5, embeddings, vault identity, and reindexing. |
| `watcher.py` | Change watching and recovery through scans. |
| `graph.py`, `daily.py` | Backlinks, tags, and daily summaries. |

Tool descriptions, error messages, confirmations, status labels, and daily task
headings are in English. Tool names, arguments, and resource URIs are unchanged.

## Invariants

1. The vault is the source of truth; derived indexes can be rebuilt.
2. Every note path is resolved and validated within the vault. Traversal is rejected.
3. Creating or updating notes preserves valid YAML frontmatter and existing keys.
4. Replacing nonempty content requires an exact backup before publishing the write.
5. Tools expose semantic errors through `ToolError`.
6. Indexes and backups stay outside the vault and do not depend on the installed package.
7. Automated tests use only synthetic vaults.

## Configuration and lifecycle

`--project DIR` loads only `DIR/brain.toml`. It does not search parent directories
or fall back to global variables. Relative paths are resolved from the project.
Default indexes are stored in the project's `.brain/projects/<hash>`;
`index_dir` or `--index-dir` can select another location outside the vault.

Without `--project`, `VAULT_PATH` is required, and `BRAIN_INDEX_DIR` can replace
`<cwd>/.brain`. Explicit project mode is recommended for clients. Each process
leases its index directory; concurrent clients need separate directories.
`brain://status` exposes the effective configuration and status.

FTS5 is built at startup. The semantic model loads on demand, and search combines
both rankings using Reciprocal Rank Fusion. If the model fails, search retains
literal matches when available. The watcher retries transient errors, and
shutdown releases per-instance resources.

## Integrity and limits

Writes use temporary files, synchronization, and atomic publication. Creation
does not overwrite an occupied path, and updates can require a SHA-256 revision.
Updated YAML preserves keys and values but may normalize formatting and comments;
backups preserve the original bytes.

Comparison with external editors is optimistic. Separate indexes do not
necessarily reflect the same instant during changes. The model represents the
title, tags, and first 1000 characters of the body; FTS5 indexes the entire body.
See the [README](../README.md) for filesystem, concurrency, recovery, and quality
evaluation limits, and [SECURITY.md](../SECURITY.md) for privacy.
