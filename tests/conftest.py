"""Fixtures compartidos: vaults para tests (nunca el vault real)."""

from pathlib import Path

import pytest

from brain_mcp.vault import Vault, copy_fixture_vault

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixture_vault() -> Vault:
    """Vault fixture estático (solo lectura)."""
    return Vault(FIXTURES_DIR / "vault", backup_dir=Path("/tmp/opencode/brain-tests"))


@pytest.fixture
def tmp_vault(tmp_path: Path) -> Vault:
    """Copia del vault fixture en tmp_path, para tests de CRUD."""
    return copy_fixture_vault(FIXTURES_DIR / "vault", tmp_path / "vault", tmp_path / ".brain")
