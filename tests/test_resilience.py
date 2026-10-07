"""Integridad observable ante fallos, cambios externos y ciclos de vida reales."""

import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from brain_mcp.config import Config
from brain_mcp.daily import daily_summary
from brain_mcp.index import FtsIndex
from brain_mcp.runtime import BrainRuntime
from brain_mcp.semantic import SemanticIndex
from brain_mcp.server import create_server
from brain_mcp.vault import (
    NoteAlreadyExistsError,
    NoteNotFoundError,
    PathTraversalError,
    Vault,
    VaultError,
)
from brain_mcp.watcher import VaultWatcher


@pytest.fixture(params=[FtsIndex, SemanticIndex], ids=["fts", "semantic"])
def index(request, tmp_vault, tmp_path, monkeypatch):
    def embed(self, texts):
        return [np.eye(1, 384, dtype=np.float32).tobytes() for _ in texts]

    monkeypatch.setattr(SemanticIndex, "_embed", embed)
    result = request.param(tmp_vault, tmp_path / "index.db")
    result.reindex()
    yield result
    result.close()


def test_failed_replace_keeps_original_and_removes_temporary(tmp_vault, monkeypatch):
    path = tmp_vault.root / "notes/ideas.md"
    original = path.read_bytes()

    def fail(*args):
        raise OSError("disco lleno")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(VaultError, match="disco lleno"):
        tmp_vault.append_to_note("notes/ideas.md", "nuevo")
    assert path.read_bytes() == original
    assert not list(path.parent.glob(".brain-*.tmp"))


def test_failed_fsync_does_not_publish_note(tmp_vault, monkeypatch):
    def fail(*args):
        raise OSError("fsync falló")

    monkeypatch.setattr(os, "fsync", fail)
    with pytest.raises(VaultError, match="fsync falló"):
        tmp_vault.create_note("failed.md", "contenido")
    assert not (tmp_vault.root / "failed.md").exists()
    assert not list(tmp_vault.root.glob(".brain-*.tmp"))


def test_create_does_not_overwrite_file_created_at_publication(tmp_vault, monkeypatch):
    original_link = os.link

    def competing_link(source, target):
        Path(target).write_text("contenido del otro creador")
        return original_link(source, target)

    monkeypatch.setattr(os, "link", competing_link)
    with pytest.raises(NoteAlreadyExistsError):
        tmp_vault.create_note("race.md", "mi contenido")
    assert (tmp_vault.root / "race.md").read_text() == "contenido del otro creador"
    assert not list(tmp_vault.root.glob(".brain-*.tmp"))


def test_external_edit_during_backup_is_preserved(tmp_vault, monkeypatch):
    path = tmp_vault.root / "notes/ideas.md"
    original_backup = tmp_vault._backup

    def backup_and_edit(note):
        original_backup(note)
        path.write_text("edición externa")

    monkeypatch.setattr(tmp_vault, "_backup", backup_and_edit)
    with pytest.raises(VaultError, match="cambió durante"):
        tmp_vault.update_section("notes/ideas.md", "Productividad", "nuevo")
    assert path.read_text() == "edición externa"
    assert "pomodoro" in next(tmp_vault.backup_dir.glob("*.md")).read_text()


def test_backups_preserve_bytes_comments_and_duplicate_names(tmp_vault):
    raw = b"---\r\ntitle: Test # conservar comentario\r\ntags: [test]\r\n---\r\n## A\r\nviejo\r\n"
    for rel in ["a/same.md", "b/same.md"]:
        path = tmp_vault.root / rel
        path.parent.mkdir()
        path.write_bytes(raw)
        tmp_vault.update_section(rel, "A", "nuevo")
    backups = list(tmp_vault.backup_dir.glob("same.*.md"))
    assert len(backups) == 2
    assert all(path.read_bytes() == raw for path in backups)


@pytest.mark.parametrize(
    "content", ["---\n: : mal\n---\ntext", "---\ntitle: T", "---\n- lista\n---\ntext"]
)
def test_invalid_yaml_is_never_overwritten(tmp_vault, content):
    path = tmp_vault.root / "bad.md"
    path.write_text(content)
    with pytest.raises(VaultError, match="frontmatter"):
        tmp_vault.append_to_note("bad.md", "nuevo")
    assert path.read_text() == content
    with pytest.raises(VaultError, match="frontmatter"):
        tmp_vault.create_note("new.md", content)
    assert not (tmp_vault.root / "new.md").exists()


def test_shared_vault_serializes_concurrent_appends(tmp_vault):
    tmp_vault.create_note("concurrent.md", "base")
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda i: tmp_vault.append_to_note("concurrent.md", f"entry-{i}"), range(40)))
    lines = tmp_vault.read_note("concurrent.md").content.splitlines()
    assert all(lines.count(f"entry-{i}") == 1 for i in range(40))


def test_section_ignores_headings_in_fenced_code_and_handles_eof(tmp_vault):
    content = "```md\n## A\nfalso\n```\n## A\nantiguo\n~~~\n# ejemplo\n~~~\n# Conservar\nfin"
    tmp_vault.create_note("fences.md", content)
    result = tmp_vault.update_section("fences.md", "A", "nuevo")
    assert result.content == "```md\n## A\nfalso\n```\n## A\nnuevo\n\n# Conservar\nfin"
    tmp_vault.create_note("eof.md", "## A")
    assert tmp_vault.update_section("eof.md", "A", "nuevo").content.count("## A") == 1
    with pytest.raises(VaultError, match="heading"):
        tmp_vault.update_section("eof.md", "A\n## B", "nuevo")


def test_path_security_and_daily_do_not_hide_symlink_escape(tmp_vault, tmp_path):
    external = tmp_path / "external.md"
    external.write_text("secret")
    link = tmp_vault.root / "daily/2026-01-01.md"
    link.symlink_to(external)
    with pytest.raises(PathTraversalError):
        daily_summary(tmp_vault, "2026-01-01")
    with pytest.raises(PathTraversalError):
        tmp_vault.list_notes()
    with pytest.raises(VaultError, match="Markdown"):
        tmp_vault.create_note(".obsidian/config.json", "overwrite")


def test_backup_failure_prevents_section_overwrite(tmp_vault, monkeypatch):
    path = tmp_vault.root / "notes/ideas.md"
    original = path.read_bytes()

    def fail(*args):
        raise PermissionError("backup sin permisos")

    monkeypatch.setattr(tmp_vault, "_backup", fail)
    with pytest.raises(VaultError, match="backup sin permisos"):
        tmp_vault.update_section("notes/ideas.md", "Productividad", "nuevo")
    assert path.read_bytes() == original


def test_index_rolls_back_entire_batch_after_mutation_failure(index, tmp_vault, monkeypatch):
    before = index._conn.execute("SELECT * FROM meta ORDER BY path").fetchall()
    tmp_vault.append_to_note("notes/ideas.md", "primera actualización")
    tmp_vault.append_to_note("notes/proyecto.md", "segunda actualización")
    original = index._index_note
    count = 0

    def fail_after_insert(*args):
        nonlocal count
        original(*args)
        count += 1
        if count == 2:
            raise RuntimeError("fallo a mitad de lote")

    monkeypatch.setattr(index, "_index_note", fail_after_insert)
    with pytest.raises(RuntimeError, match="mitad de lote"):
        index.reindex()
    assert index._conn.execute("SELECT * FROM meta ORDER BY path").fetchall() == before
    table = "notes" if isinstance(index, FtsIndex) else "embeddings"
    assert index._conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 3
    monkeypatch.setattr(index, "_index_note", original)
    assert index.reindex() == 2


def test_index_detects_content_change_with_preserved_mtime(index, tmp_vault):
    path = tmp_vault.root / "notes/ideas.md"
    stamp = path.stat().st_mtime_ns
    tmp_vault.append_to_note("notes/ideas.md", "nueva revisión")
    os.utime(path, ns=(stamp, stamp))
    assert index.reindex() == 1
    assert index.reindex() == 0


def test_index_handles_deletion_between_listing_and_read(index, tmp_vault, monkeypatch):
    original = tmp_vault.read_note

    def vanish(rel):
        if rel == "notes/ideas.md":
            (tmp_vault.root / rel).unlink(missing_ok=True)
            raise NoteNotFoundError("desapareció")
        return original(rel)

    monkeypatch.setattr(tmp_vault, "read_note", vanish)
    assert index.reindex() == 0
    assert len(index) == 2


def test_old_index_instance_rejects_rebound_database(index, tmp_path):
    root = tmp_path / "other-vault"
    root.mkdir()
    other = Vault(root, backup_dir=tmp_path / "other-backup")
    reopened = type(index)(other, index.db_path)
    try:
        with pytest.raises(VaultError, match="otro vault"):
            index.search("brain")
    finally:
        reopened.close()


@pytest.mark.parametrize("location", ["root", "inside", "symlink", "file"])
def test_config_rejects_invalid_index_locations(tmp_vault, tmp_path, location):
    if location == "root":
        path = tmp_vault.root
    elif location == "inside":
        path = tmp_vault.root / ".brain"
    elif location == "symlink":
        path = tmp_path / "link"
        path.symlink_to(tmp_vault.root, target_is_directory=True)
    else:
        path = tmp_path / "file"
        path.write_text("x")
    with pytest.raises(VaultError, match="BRAIN_INDEX_DIR"):
        Config(tmp_vault.root, path)


def test_runtime_lease_cleanup_and_lazy_semantic(tmp_vault, tmp_path):
    config = Config(tmp_vault.root, tmp_path / "runtime-index")
    first = BrainRuntime(config)
    second = BrainRuntime(config)
    with first:
        first.start()
        assert first.semantic is None
        assert first.watcher.is_alive
        with pytest.raises(VaultError, match="ocupado"):
            second.start()
        assert second.fts is None and second._lease is None
    assert first.fts is None and first.watcher is None and first._lease is None
    with second:
        assert second.get_index().search("pomodoro")
    first.close()
    second.close()


def test_runtime_closes_resources_after_startup_failure(tmp_vault, tmp_path, monkeypatch):
    runtime = BrainRuntime(Config(tmp_vault.root, tmp_path / "index"))

    def fail(self):
        raise RuntimeError("arranque falló")

    monkeypatch.setattr(VaultWatcher, "start", fail)
    with pytest.raises(RuntimeError, match="arranque falló"):
        runtime.start()
    assert runtime._lease is None and runtime.fts is None and runtime.watcher is None


def test_runtime_closes_resources_after_body_failure(tmp_vault, tmp_path):
    runtime = BrainRuntime(Config(tmp_vault.root, tmp_path / "index"))
    with pytest.raises(RuntimeError), runtime:
        raise RuntimeError("falló el servidor")
    assert runtime.fts is None and runtime.watcher is None and runtime._lease is None


def test_runtime_closes_remaining_resources_if_one_close_fails(tmp_vault, tmp_path, monkeypatch):
    runtime = BrainRuntime(Config(tmp_vault.root, tmp_path / "index"))
    runtime.start()
    lease = runtime._lease
    index = runtime.fts
    original = index.close

    def fail():
        original()
        raise RuntimeError("fallo de cierre")

    monkeypatch.setattr(index, "close", fail)
    with pytest.raises(RuntimeError, match="fallo de cierre"):
        runtime.close()
    with pytest.raises(sqlite3.ProgrammingError):
        lease.execute("SELECT 1")
    assert runtime.watcher is None


async def test_servers_are_independent_and_reject_stale_revision(tmp_vault, tmp_path):
    other_root = tmp_path / "other"
    other_root.mkdir()
    first = BrainRuntime(Config(tmp_vault.root, tmp_path / "first-index"))
    second = BrainRuntime(Config(other_root, tmp_path / "second-index"))
    try:
        async with Client(create_server(first)) as a, Client(create_server(second)) as b:
            await a.call_tool("create_note", {"path": "isolated.md", "content": "solo A"})
            with pytest.raises(ToolError, match="no encontrada"):
                await b.call_tool("read_note", {"path": "isolated.md"})
            read = await a.call_tool("read_note", {"path": "isolated.md"})
            assert "revision:" in read.data and "updated:" in read.data
            revision = first.get_vault().read_note("isolated.md").revision
            await a.call_tool(
                "update_note",
                {"path": "isolated.md", "text": "primera", "expected_revision": revision},
            )
            with pytest.raises(ToolError, match="revisión cambió"):
                await a.call_tool(
                    "update_note",
                    {"path": "isolated.md", "text": "segunda", "expected_revision": revision},
                )
            assert "segunda" not in first.get_vault().read_note("isolated.md").content
    finally:
        first.close()
        second.close()


async def test_literal_search_survives_model_failure_and_status_recovers(
    tmp_vault, tmp_path, monkeypatch
):
    runtime = BrainRuntime(Config(tmp_vault.root, tmp_path / "index"))

    def fail(self, texts):
        raise VaultError("modelo offline")

    monkeypatch.setattr(SemanticIndex, "_embed", fail)
    try:
        async with Client(create_server(runtime)) as client:
            result = await client.call_tool("search", {"query": "pomodoro"})
            assert "notes/ideas.md" in result.data
            status = await client.read_resource("brain://status")
            assert "degradada" in status[0].text
            with pytest.raises(ToolError, match="sin coincidencias literales"):
                await client.call_tool("search", {"query": "no-existe"})
            monkeypatch.setattr(
                SemanticIndex,
                "_embed",
                lambda self, texts: [np.eye(1, 384, dtype=np.float32).tobytes() for _ in texts],
            )
            await client.call_tool("search", {"query": "pomodoro"})
            assert "semántica=lista" in runtime.status()
    finally:
        runtime.close()


def test_watcher_recovers_from_reindex_error(tmp_vault, monkeypatch):
    watcher = VaultWatcher(tmp_vault)
    calls = 0

    def reindex():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("error temporal")
        watcher.last_error = None

    monkeypatch.setattr(watcher, "reindex", reindex)
    monkeypatch.setattr("brain_mcp.watcher.watch", lambda *args, **kwargs: iter([set(), set()]))
    watcher._run()
    assert calls == 2
    assert watcher.last_error is None


def test_model_exception_is_a_semantic_error(tmp_vault, tmp_path):
    class BrokenModel:
        def embed(self, texts):
            raise RuntimeError("modelo corrupto")

    index = SemanticIndex(tmp_vault, tmp_path / "semantic.db")
    index._model = BrokenModel()
    try:
        with pytest.raises(VaultError, match="modelo semántico no disponible"):
            index.search("brain")
    finally:
        index.close()


@pytest.mark.parametrize("operation", ["fsync", "link"])
def test_backup_publication_failure_leaves_no_partial_backup(tmp_vault, monkeypatch, operation):
    path = tmp_vault.root / "notes/ideas.md"
    original = path.read_bytes()

    def fail(*args):
        raise OSError("falló publicación de backup")

    monkeypatch.setattr(os, operation, fail)
    with pytest.raises(VaultError, match="publicación de backup"):
        tmp_vault.update_section("notes/ideas.md", "Productividad", "nuevo")
    assert path.read_bytes() == original
    assert list(tmp_vault.backup_dir.iterdir()) == []


def test_partial_backup_write_never_publishes_a_markdown_file(tmp_vault, monkeypatch):
    from contextlib import contextmanager

    path = tmp_vault.root / "notes/ideas.md"
    original = path.read_bytes()
    original_fdopen = os.fdopen

    @contextmanager
    def failing_fdopen(fd, mode):
        with original_fdopen(fd, mode) as file:

            class PartialWriter:
                def write(self, data):
                    file.write(data[: len(data) // 2])
                    raise OSError("disco lleno durante backup")

            yield PartialWriter()

    monkeypatch.setattr(os, "fdopen", failing_fdopen)
    with pytest.raises(VaultError, match="disco lleno durante backup"):
        tmp_vault.update_section("notes/ideas.md", "Productividad", "nuevo")
    assert path.read_bytes() == original
    assert list(tmp_vault.backup_dir.iterdir()) == []
