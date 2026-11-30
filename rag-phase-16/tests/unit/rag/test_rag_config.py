"""config/rag.yaml: models and endpoint live in config, not in code."""

from pathlib import Path

import pytest

from rag_core.rag.infrastructure.config import load_settings, settings_from_dict
from rag_core.shared_kernel.errors import InvariantError

pytestmark = [pytest.mark.rag, pytest.mark.retrieval]

ROOT = Path(__file__).resolve().parents[3]


def test_shipped_config_matches_phase2_decisions() -> None:
    s = load_settings(ROOT / "config" / "rag.yaml")
    assert s.ollama.base_url == "http://localhost:11434"
    assert s.embedding.model == "bge-m3:latest" and s.embedding.dim == 1024
    assert s.generation.model == "qwen3:8b" and s.generation.think is False
    assert (
        s.generation.options["temperature"] <= 0.3
        and s.generation.options["num_ctx"] == 8192
    )
    assert s.retrieval.rrf_k == 60 and s.retrieval.top_k == 5
    assert s.retrieval.near_duplicate_threshold == 0.80
    assert 8 <= s.embedding.batch_size <= 32
    assert s.ollama.generate_timeout_s >= 120 and s.ollama.connect_timeout_s <= 5
    assert s.index.path.startswith(".rag-index/")
    assert (ROOT / s.qa.prompt_dir / "answer.yaml").is_file()
    assert s.ingestion.lvm.enabled is False
    assert s.ingestion.lvm.dpi == 150
    assert s.ingestion.lvm.model_id == "lvm-qwen2.5vl-3b"
    assert (ROOT / s.ingestion.lvm.prompt_dir / "page_text.yaml").is_file()
    assert s.qa.promote_min_judge_total is None
    assert s.knowledge.embedding_dedup.enabled is False
    assert s.knowledge.embedding_dedup.same_threshold == 0.92
    assert s.knowledge.embedding_dedup.borderline_low == 0.75
    assert s.knowledge.embedding_dedup.prompt_id == "knowledge.embedding_dedup"
    assert (
        ROOT / s.knowledge.embedding_dedup.prompt_dir / "embedding_dedup.yaml"
    ).is_file()
    assert s.ike.similar_issue_min_score == 0.25
    assert s.qa.related_refs.use_ike is True
    assert s.ike.graph_path == "results/phase-09/ike-graph.json"


def test_defaults_when_sections_missing() -> None:
    s = settings_from_dict({})
    assert s.generation.model == "qwen3:8b" and s.context.budget_tokens == 3500
    assert s.ingestion.lvm.enabled is False and s.ingestion.lvm.dpi == 150
    assert s.knowledge.embedding_dedup.enabled is False
    assert s.knowledge.embedding_dedup.same_threshold == 0.92
    assert s.ike.similar_issue_min_score == 0.25
    assert s.qa.related_refs.use_ike is True
    assert s.ike.graph_path == "results/phase-09/ike-graph.json"


def test_unknown_keys_rejected() -> None:
    with pytest.raises(InvariantError, match="unknown keys"):
        settings_from_dict({"embedding": {"modle": "x"}})
    with pytest.raises(InvariantError, match="unknown config sections"):
        settings_from_dict({"cloud": {}})
    with pytest.raises(InvariantError, match="mapping"):
        settings_from_dict({"qa": ["x"]})


def test_index_cache_is_gitignored() -> None:
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".rag-index/" in text
    assert "results/phase-09/ike-graph.json" in text
