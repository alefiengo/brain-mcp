"""Shared fixtures: test vaults (never the real vault)."""

from pathlib import Path

import pytest

from brain_mcp.vault import Vault, copy_fixture_vault

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixture_vault() -> Vault:
    """Static fixture vault (read-only)."""
    return Vault(FIXTURES_DIR / "vault", backup_dir=Path("/tmp/opencode/brain-tests"))


@pytest.fixture
def tmp_vault(tmp_path: Path) -> Vault:
    """Copy of the fixture vault in tmp_path for CRUD tests."""
    return copy_fixture_vault(FIXTURES_DIR / "vault", tmp_path / "vault", tmp_path / ".brain")
