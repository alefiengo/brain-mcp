# Contributing to brain-mcp

Requires Python >=3.12 and uv. From the checkout:

```bash
uv sync --locked
git config core.hooksPath .githooks
uv run ruff check --fix
uv run ruff format
uv run pytest
```

The hook is local to each checkout. The suite requires >=90% coverage; the first
semantic test needs to download the model. Use only the synthetic vaults in
`tests/fixtures/`, copying them to temporary directories for writes.

Before modifying code, read [AGENTS.md](AGENTS.md), the
[architecture](docs/architecture.md), and the [roadmap](docs/roadmap.md).
Use cohesive commits with titles that explain the change, following
Conventional Commits (`feat`, `fix`, `docs`, `chore`). Breaking changes to tools
or configuration must be explicitly declared.

In a pull request, explain the problem, resulting behavior, and validation.
Add regression tests for behavior changes. To check the distribution, run
`uv build` and follow the wheel test described in the
[publishing guide](docs/publishing.md).

Indexes, backups, personal vaults, and local configurations stay out of Git
and the package. Avoid personal paths or private content in examples, logs,
and reports. See [SECURITY.md](SECURITY.md) for vulnerabilities.

## Pull requests

Work on a branch and open a pull request against `main`. Describe the problem,
resulting behavior, and checks performed. Use only synthetic fixtures in examples
and tests. Keep documentation up to date when tools, configuration, or public
behavior change.

The main branch requires pull requests, resolved conversations, and the
`quality (3.12)` and `quality (3.14)` checks with the branch up to date. It does
not require another person's approval while the project has a single maintainer.
Merges use squash or rebase; completed branches are deleted automatically.

Use `uv` for dependencies, preserve `uv.lock`, and avoid unrelated updates.
Run `uv build` before proposing distribution changes. See the
[publishing guide](docs/publishing.md) to validate the wheel and metadata.
