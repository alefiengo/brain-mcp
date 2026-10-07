"""Configuration validated before opening resources or writing artifacts."""

import hashlib
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from brain_mcp.vault import VaultError


def default_index_dir() -> Path:
    """Legacy mode artifacts in the working directory, independent of the installed package."""
    return Path.cwd() / ".brain"


@dataclass(frozen=True)
class Config:
    vault_path: Path
    index_dir: Path
    project_path: Path | None = None

    def __post_init__(self):
        root = self.vault_path.expanduser().resolve()
        index = self.index_dir.expanduser().resolve()
        if not root.is_dir():
            raise VaultError(f"the vault is not a valid directory: {root}")
        if index.is_relative_to(root):
            raise VaultError("BRAIN_INDEX_DIR must be outside the vault")
        if index.exists() and not index.is_dir():
            raise VaultError(f"BRAIN_INDEX_DIR is not a directory: {index}")
        object.__setattr__(self, "vault_path", root)
        object.__setattr__(self, "index_dir", index)

    @classmethod
    def from_project(cls, project: Path | str, *, index_dir: str | None = None):
        """Load only the explicit project's brain.toml, without environment or parent fallback."""
        root = Path(project).expanduser().resolve()
        if not root.is_dir():
            raise VaultError(f"the project is not a valid directory: {root}")
        path = root / "brain.toml"
        if not path.resolve().is_relative_to(root):
            raise VaultError(f"brain.toml must be inside the project: {root}")
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise VaultError(
                f"could not read {path}: {exc}; configure the vault for this project "
                "(global VAULT_PATH will not be used)"
            ) from exc
        values = data.get("brain")
        if set(data) != {"brain"} or not isinstance(values, dict):
            raise VaultError(f"{path}: only the [brain] table is required")
        if set(values) - {"vault", "index_dir"}:
            raise VaultError(f"{path}: allowed keys: vault, index_dir")
        vault = cls._project_path(values.get("vault"), root, "vault")
        if index_dir is not None:
            index = cls._project_path(index_dir, root, "index_dir")
        elif "index_dir" in values:
            index = cls._project_path(values["index_dir"], root, "index_dir")
        else:
            identity = hashlib.sha256(f"{root}\0{vault}".encode()).hexdigest()
            index = root / ".brain" / "projects" / identity
        return cls(vault, index, root)

    @staticmethod
    def _project_path(value, root: Path, field: str) -> Path:
        if not isinstance(value, str) or not value.strip() or "\0" in value:
            raise VaultError(f"brain.toml: {field} must be a nonempty path")
        path = Path(value).expanduser()
        return (path if path.is_absolute() else root / path).resolve()

    @classmethod
    def from_env(cls):
        vault = os.environ.get("VAULT_PATH")
        if not vault:
            raise VaultError("VAULT_PATH is not set: brain cannot locate the vault")
        return cls(Path(vault), Path(os.environ.get("BRAIN_INDEX_DIR") or default_index_dir()))
