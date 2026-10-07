"""Evaluación reproducible de recuperación con modelo real y distractores."""

from pathlib import Path

import yaml

from brain_mcp.index import FtsIndex
from brain_mcp.semantic import SemanticIndex
from brain_mcp.tools import _hybrid_search
from brain_mcp.vault import Vault

FIXTURE = Path(__file__).parent / "fixtures" / "retrieval"


def test_semantic_ranking_against_labeled_corpus(tmp_path):
    cases = yaml.safe_load((FIXTURE / "cases.yaml").read_text())
    vault = Vault(FIXTURE / "vault", backup_dir=tmp_path / "backup")
    index = SemanticIndex(vault, tmp_path / "semantic.db")
    fts = FtsIndex(vault, tmp_path / "fts.db")
    try:
        index.reindex()
        assert len(index) >= 2 * len(cases)
        ranks = []
        for case in cases:
            paths = [hit.path for hit in index.search(case["query"], limit=len(index))]
            rank = paths.index(case["relevant"]) + 1 if case["relevant"] in paths else None
            ranks.append(rank)
            hybrid = _hybrid_search(fts, index, case["query"])
            hybrid_paths = [
                line[2:].split(" — ")[0] for line in hybrid.splitlines() if line.startswith("- ")
            ]
            assert case["relevant"] in hybrid_paths[:3], (case, hybrid)
            assert vault.read_note(case["relevant"]).title in hybrid
        recall_at_3 = sum(rank is not None and rank <= 3 for rank in ranks) / len(cases)
        mrr = sum(1 / rank if rank else 0 for rank in ranks) / len(cases)
        print(f"\nRetrieval: recall@3={recall_at_3:.3f}, MRR={mrr:.3f}, ranks={ranks}")
        assert recall_at_3 == 1.0, list(zip(cases, ranks, strict=True))
        assert mrr >= 0.8, list(zip(cases, ranks, strict=True))
    finally:
        index.close()
        fts.close()
