# Publishing

The public repository starts with a single sanitized initial version. Earlier
development history and its indexes are retained outside the public remote.
Do not push branches, tags, or bundles from that history.

## Validation before publishing

```bash
uv sync --locked
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked pytest
uv build
```

Install the wheel in a temporary environment and test `brain-mcp --project DIR --check`
outside the checkout, with `brain.toml` pointing to a synthetic vault. Default
indexes must stay inside the project and outside the vault and installation
environment. In legacy mode, they belong in `<cwd>/.brain`.

Check that the wheel declares `License-Expression: MIT`, includes `LICENSE`, and
contains no indexes, backups, or private configurations. The source distribution
must include the synthetic fixtures needed to run the tests.

Before pushing changes, review `git diff --check`, `git status`, and tracked files.
Do not publish `.brain/`, `.env`, personal vaults, or client configurations.
The contents of the history are also part of what is published.

## GitHub

- `main` branch: require pull requests, resolved conversations, and linear history;
  block force pushes and deletion, with no administrator exceptions.
- Required checks: `quality (3.12)` and `quality (3.14)`, with the branch up to date.
- Allow squash and rebase, and automatically delete merged branches.
- Enable Dependabot, dependency alerts, and private vulnerability reports.
- Keep the description, topics, policies, and forms aligned with the project.

CI configuration does not prove that a run succeeded. Verify the actual result
on GitHub; if Actions is disabled for the account, resolve that restriction before
merging new pull requests. Do not weaken protection to bypass it.

## Releases

Before creating a tag, review the version in `pyproject.toml`, tests, and artifacts.
Publish brief notes covering behavior, compatibility, and relevant limits.
Use `v0.1.0` for the first release; publishing the repository does not imply
publishing the package on PyPI. Do not invent a changelog for private development stages.
