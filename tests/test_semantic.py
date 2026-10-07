"""Tests de búsqueda semántica (fastembed + sqlite-vec) e híbrida."""

import pytest

from brain_mcp.semantic import EMBED_DIM, MODEL_NAME, SemanticIndex
from brain_mcp.tools import _rrf_fuse


@pytest.fixture
def semantic(tmp_vault, tmp_path) -> SemanticIndex:
    idx = SemanticIndex(tmp_vault, tmp_path / ".brain" / "index.db")
    idx.reindex()
    yield idx
    idx.close()


def test_model_and_dim_constants():
    assert EMBED_DIM == 384
    assert "MiniLM" in MODEL_NAME


def test_reindex_indexes_all_notes(semantic):
    assert len(semantic) == 3


def test_semantic_search_finds_by_meaning(semantic):
    # paráfrasis de "productividad / pomodoro" en notes/ideas.md
    hits = semantic.search("cómo organizarme para trabajar enfocado")
    paths = [h.path for h in hits]
    assert paths[0] == "notes/ideas.md"


def test_semantic_search_ranks_server_notes_above_daily(semantic):
    hits = semantic.search("servidor que actúa como memoria para el asistente")
    paths = [h.path for h in hits]
    # Ambas notas describen un servidor MCP; la daily es un distractor.
    assert set(paths[:2]) == {"notes/proyecto.md", "notes/ideas.md"}


def test_semantic_search_low_score_for_gibberish(semantic):
    hits = semantic.search("zzz-inexistente qqq")
    assert all(h.score < 0.3 for h in hits)


def test_semantic_search_empty_query(semantic):
    assert semantic.search("   ") == []


def test_semantic_scores_bounded(semantic):
    for hit in semantic.search("tareas del día"):
        assert -1.0 <= hit.score <= 1.0


def test_reindex_incremental_skips_unchanged(semantic, tmp_vault):
    assert semantic.reindex(incremental=True) == 0
    tmp_vault.create_note("notes/nueva.md", "nota sobre jardinería urbana")
    assert semantic.reindex(incremental=True) == 1
    paths = [h.path for h in semantic.search("plantas en casa")]
    assert "notes/nueva.md" in paths[:3]


def test_reindex_removes_deleted(semantic, tmp_vault):
    tmp_vault.delete_note("notes/ideas.md")
    semantic.reindex(incremental=True)
    assert len(semantic) == 2


def test_index_persists_across_instances(tmp_vault, tmp_path):
    db = tmp_path / ".brain" / "index.db"
    idx = SemanticIndex(tmp_vault, db)
    idx.reindex()
    idx.close()
    # segunda instancia: los embeddings ya están y se pueden buscar sin re-indexar
    reopened = SemanticIndex(tmp_vault, db)
    try:
        hits = reopened.search("cómo organizarme para trabajar enfocado")
        assert hits
        assert all(h.path.startswith(("notes/", "daily/")) for h in hits)
    finally:
        reopened.close()


def test_rrf_fuse_merges_rankings():
    from brain_mcp.index import SearchHit
    from brain_mcp.semantic import SemanticHit

    fts = [SearchHit("a.md", "A", "snip", -1.0), SearchHit("b.md", "B", "", -2.0)]
    sem = [SemanticHit("b.md", "B", 0.8), SemanticHit("c.md", "C", 0.7)]
    fused = _rrf_fuse(fts, sem)
    paths = [p for p, _, _ in fused]
    # b.md aparece en ambos rankings → mejor score fusionado
    assert paths[0] == "b.md"
    assert set(paths) == {"a.md", "b.md", "c.md"}
    scores = {p: s for p, s, _ in fused}
    assert scores["b.md"] > scores["a.md"]
    assert scores["b.md"] > scores["c.md"]


def test_rrf_fuse_respects_limit():
    from brain_mcp.index import SearchHit

    fts = [SearchHit(f"n{i}.md", f"N{i}", "", -i) for i in range(20)]
    assert len(_rrf_fuse(fts, [], limit=5)) == 5
