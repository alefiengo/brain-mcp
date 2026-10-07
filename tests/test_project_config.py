"""Selección explícita de proyecto y aislamiento frente a configuraciones heredadas."""

import json
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from brain_mcp import cli
from brain_mcp.config import Config, default_index_dir
from brain_mcp.vault import Vault, VaultError, copy_fixture_vault


def write_config(project, text):
    project.mkdir(exist_ok=True)
    (project / "brain.toml").write_text(text)
    return project


def test_project_paths_ignore_cwd_and_environment(tmp_vault, tmp_path, monkeypatch):
    project = write_config(tmp_path / "project", '[brain]\nvault="../vault"\nindex_dir="cache"\n')
    monkeypatch.setenv("VAULT_PATH", "/wrong-vault")
    monkeypatch.setenv("BRAIN_INDEX_DIR", "/wrong-index")
    monkeypatch.chdir(tmp_vault.root)
    config = Config.from_project(project)
    assert config.vault_path == tmp_vault.root
    assert config.index_dir == project / "cache"
    assert config.project_path == project
    assert not config.index_dir.exists()


def test_default_indices_isolate_project_and_vault(tmp_vault, tmp_path):
    first = write_config(tmp_path / "a", '[brain]\nvault="../vault"\n')
    second = write_config(tmp_path / "b", '[brain]\nvault="../vault"\n')
    a, b = Config.from_project(first), Config.from_project(second)
    assert a.index_dir != b.index_dir
    assert a.index_dir.is_relative_to(first / ".brain" / "projects")
    assert b.index_dir.is_relative_to(second / ".brain" / "projects")
    assert Config.from_project(first).index_dir == a.index_dir
    other = tmp_path / "other"
    other.mkdir()
    (first / "brain.toml").write_text('[brain]\nvault="../other"\n')
    assert Config.from_project(first).index_dir != a.index_dir


@pytest.mark.parametrize(
    "text, message",
    [
        ("[brain", "no se pudo leer"),
        ('[other]\nvault="x"', "tabla"),
        ('brain="x"', "tabla"),
        ('[brain]\nvault="x"\nunknown=true', "claves permitidas"),
        ("[brain]\n", "vault debe"),
        ("[brain]\nvault=3", "vault debe"),
        ('[brain]\nvault=" "', "vault debe"),
        ('[brain]\nvault="../missing"', "vault no es"),
        ('[brain]\nvault="../vault"\nindex_dir=false', "index_dir debe"),
        ('[brain]\nvault="../vault"\nindex_dir="../vault/cache"', "fuera del vault"),
    ],
)
def test_invalid_project_config_fails_closed(tmp_vault, tmp_path, text, message):
    project = write_config(tmp_path / "project", text)
    with pytest.raises(VaultError, match=message):
        Config.from_project(project)


def test_project_does_not_inherit_parent_config_or_env(tmp_vault, tmp_path, monkeypatch):
    write_config(tmp_path, '[brain]\nvault="vault"\n')
    child = tmp_path / "child"
    child.mkdir()
    monkeypatch.setenv("VAULT_PATH", str(tmp_vault.root))
    with pytest.raises(VaultError, match="no se usará VAULT_PATH global"):
        Config.from_project(child)
    with pytest.raises(VaultError, match="proyecto no es"):
        Config.from_project(child / "missing")


def test_project_rejects_external_config_symlink(tmp_vault, tmp_path):
    parent = write_config(tmp_path, '[brain]\nvault="vault"\n')
    child = tmp_path / "child"
    child.mkdir()
    (child / "brain.toml").symlink_to(parent / "brain.toml")
    with pytest.raises(VaultError, match="dentro del proyecto"):
        Config.from_project(child)


def test_project_invalid_utf8_is_useful_error(tmp_path):
    (tmp_path / "brain.toml").write_bytes(b"\xff")
    with pytest.raises(VaultError, match="no se pudo leer"):
        Config.from_project(tmp_path)


def test_project_expands_home(tmp_path):
    assert Config._project_path("~", tmp_path, "vault") == Path.home().resolve()
    with pytest.raises(VaultError, match="ruta no vacía"):
        Config._project_path("\0", tmp_path, "vault")


def test_check_reports_project_without_creating_indices(tmp_vault, tmp_path, monkeypatch, capsys):
    project = write_config(tmp_path / "project", '[brain]\nvault="../vault"\nindex_dir="cache"\n')
    monkeypatch.setattr(sys, "argv", ["brain-mcp", "--project", str(project), "--check"])
    cli.main()
    result = json.loads(capsys.readouterr().out)
    assert result == {
        "project": str(project),
        "vault": str(tmp_vault.root),
        "index_dir": str(project / "cache"),
    }
    assert not (project / "cache").exists()


def test_legacy_check_and_missing_config(tmp_vault, monkeypatch, capsys):
    monkeypatch.setenv("VAULT_PATH", str(tmp_vault.root))
    monkeypatch.setattr(sys, "argv", ["brain-mcp", "--check"])
    cli.main()
    assert json.loads(capsys.readouterr().out)["project"] is None
    monkeypatch.delenv("VAULT_PATH")
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert "VAULT_PATH" in capsys.readouterr().err


async def test_two_stdio_projects_ignore_global_vault(tmp_vault, tmp_path):
    other = copy_fixture_vault(tmp_vault.root, tmp_path / "other", tmp_path / "other-backup")
    transports = []
    for name, vault in [("a", tmp_vault), ("b", other)]:
        project = write_config(
            tmp_path / name, f'[brain]\nvault="{vault.root}"\nindex_dir="cache"\n'
        )
        transports.append(
            StdioTransport(
                command=sys.executable,
                args=["-m", "brain_mcp.cli", "--project", str(project)],
                env={"VAULT_PATH": str(tmp_vault.root), "BRAIN_INDEX_DIR": str(tmp_path / "wrong")},
                keep_alive=False,
                log_file=tmp_path / f"{name}.log",
            )
        )
    async with (
        Client(transports[0], timeout=20) as first,
        Client(transports[1], timeout=20) as second,
    ):
        await first.call_tool("create_note", {"path": "only-a.md", "content": "solo proyecto A"})
        await second.call_tool("create_note", {"path": "only-b.md", "content": "solo proyecto B"})
        for client, name, vault in [(first, "a", tmp_vault), (second, "b", other)]:
            status = await client.read_resource("brain://status")
            assert f"proyecto={tmp_path / name}" in status[0].text
            assert f"ruta_vault={vault.root}" in status[0].text
            result = await client.call_tool("read_note", {"path": f"only-{name}.md"})
            assert f"proyecto {name.upper()}" in result.data
    assert not (tmp_vault.root / "only-b.md").exists()
    assert not (other.root / "only-a.md").exists()
    assert not (tmp_path / "wrong").exists()


def test_explicit_client_indices_override_file_without_changing_vault(tmp_vault, tmp_path):
    project = write_config(tmp_path / "project", '[brain]\nvault="../vault"\nindex_dir="cache"\n')
    config = Config.from_project(project, index_dir="codex-cache")
    assert config.vault_path == tmp_vault.root
    assert config.index_dir == project / "codex-cache"
    with pytest.raises(VaultError, match="fuera del vault"):
        Config.from_project(project, index_dir=str(tmp_vault.root))


def test_client_index_option_requires_project(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["brain-mcp", "--index-dir", "cache"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert "requiere --project" in capsys.readouterr().err


def test_legacy_defaults_follow_cwd_and_explicit_override(tmp_vault, tmp_path, monkeypatch):
    work = tmp_path / "working"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setenv("VAULT_PATH", str(tmp_vault.root))
    monkeypatch.delenv("BRAIN_INDEX_DIR", raising=False)
    assert default_index_dir() == work / ".brain"
    assert Config.from_env().index_dir == work / ".brain"
    vault = Vault(tmp_vault.root)
    vault.update_section("notes/ideas.md", "Productividad", "contenido reemplazado")
    assert list((work / ".brain" / "backup").glob("*.md"))
    monkeypatch.setenv("BRAIN_INDEX_DIR", str(tmp_path / "explicit"))
    assert Config.from_env().index_dir == tmp_path / "explicit"


def test_project_default_ignores_server_cwd(tmp_vault, tmp_path, monkeypatch):
    project = write_config(tmp_path / "project", '[brain]\nvault="../vault"\n')
    monkeypatch.chdir(tmp_vault.root)
    config = Config.from_project(project)
    assert config.index_dir.is_relative_to(project / ".brain")
    assert not config.index_dir.exists()
