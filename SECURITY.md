# Security policy

Fixes are applied to the `main` branch and the current version. Older release
branches are not maintained. Install dependencies from `uv.lock`.

## Reporting a vulnerability

Use [GitHub's private reporting form](https://github.com/alefiengo/brain-mcp/security/advisories/new).
Include the version or commit, platform, impact, and reproducible steps using a
synthetic vault. Do not attach real notes, indexes, backups, or credentials, and
avoid publishing exploitation details in issues or pull requests.

## Trust boundaries

The server can read and write within the selected vault. Configure an explicit
path per project and check `brain://status` before writing. Note paths are
validated against the vault; indexes and backups must stay outside it.

Note content and MCP responses may be visible to the client and its model
provider. Embeddings are computed locally; the first search may download the
public model. This server does not control which data the MCP client transmits
or how that client stores data.

Backups and indexes contain vault information: keep their permissions, backup
strategy, and location under your control, and do not publish them. Write and
revision protections do not eliminate all races with external editors.
See the concurrency and filesystem limits in the [README](README.md).

We consider access outside the vault, exposure of notes or backups, and data
corruption caused by untrusted input to be vulnerabilities. Report issues with
MCP clients or dependencies to their respective maintainers.
