"""Embedding near-dedup with fake embedder/chat (no Ollama)."""

from __future__ import annotations

from pathlib import Path

import pytest

from rag_core.knowledge.domain.dedup import ExactGroup, TextRecord
from rag_core.knowledge.domain.embedding_dedup import (
    DEFAULT_SYSTEM,
    EmbeddingDedupConfig,
    EmbeddingNearDedup,
    TextPair,
    eligible_embedding_pairs,
    exact_pair_keys,
)
from rag_core.knowledge.infrastructure.prompt_yaml import load_embedding_dedup_prompt
from rag_core.shared_kernel.errors import InvariantError
from tests.fixtures.rag.fakes import FakeChat, FakeEmbedder

REPO = Path(__file__).resolve().parents[3]


def test_same_threshold_marks_duplicate_without_llm() -> None:
    emb = FakeEmbedder()
    chat = FakeChat(reply='{"verdict": "different"}')
    svc = EmbeddingNearDedup(
        emb, chat, EmbeddingDedupConfig(same_threshold=0.5, borderline_low=0.3)
    )
    # Identical text → high cosine with bag-of-concepts FakeEmbedder.
    decision = svc.decide_pair(
        TextPair("a", "b", "controller RAM upgrade", "controller RAM upgrade")
    )
    assert decision.verdict == "same" and decision.source == "cosine"
    assert chat.calls == []


def test_below_borderline_is_different() -> None:
    emb = FakeEmbedder()
    svc = EmbeddingNearDedup(
        emb, None, EmbeddingDedupConfig(same_threshold=0.99, borderline_low=0.95)
    )
    decision = svc.decide_pair(
        TextPair("a", "b", "warehouse robotics", "board bylaws quorum")
    )
    assert decision.verdict == "different" and decision.source == "cosine"


def test_borderline_asks_llm() -> None:
    class FixedEmbedder:
        def embed(self, texts: list[str]) -> list[list[float]]:
            # Cosine of (1,0) and (0.8, 0.6) ≈ 0.8 — inside [0.7, 0.9).
            return [[1.0, 0.0], [0.8, 0.6]]

    chat = FakeChat(reply='{"verdict": "same"}')
    svc = EmbeddingNearDedup(
        FixedEmbedder(),
        chat,
        EmbeddingDedupConfig(same_threshold=0.9, borderline_low=0.7),
    )
    decision = svc.decide_pair(TextPair("a", "b", "left text", "right text"))
    assert decision.verdict == "same" and decision.source == "llm"
    assert len(chat.calls) == 1


def test_borderline_without_chat_raises() -> None:
    class FixedEmbedder:
        def embed(self, texts: list[str]) -> list[list[float]]:
            return [[1.0, 0.0], [0.8, 0.6]]

    svc = EmbeddingNearDedup(
        FixedEmbedder(),
        None,
        EmbeddingDedupConfig(same_threshold=0.9, borderline_low=0.7),
    )
    with pytest.raises(InvariantError, match="chat model"):
        svc.decide_pair(TextPair("a", "b", "left", "right"))


def test_bad_llm_verdict_raises() -> None:
    class FixedEmbedder:
        def embed(self, texts: list[str]) -> list[list[float]]:
            return [[1.0, 0.0], [0.8, 0.6]]

    chat = FakeChat(reply='{"verdict": "maybe"}')
    svc = EmbeddingNearDedup(
        FixedEmbedder(),
        chat,
        EmbeddingDedupConfig(same_threshold=0.9, borderline_low=0.7),
    )
    with pytest.raises(InvariantError, match="same|different"):
        svc.decide_pair(TextPair("a", "b", "left", "right"))


def test_config_rejects_bad_thresholds() -> None:
    with pytest.raises(InvariantError):
        EmbeddingDedupConfig(same_threshold=0.5, borderline_low=0.8)


def test_prompt_loaded_from_yaml_is_authoritative() -> None:
    prompt = load_embedding_dedup_prompt(
        REPO / "config" / "prompts" / "knowledge", "knowledge.embedding_dedup"
    )
    assert prompt.prompt_id == "knowledge.embedding_dedup"
    assert "verdict" in prompt.system
    assert '"same"' in prompt.system and '"different"' in prompt.system
    # YAML is the production source; DEFAULT_SYSTEM is only a domain test fallback.
    assert prompt.system != DEFAULT_SYSTEM


def test_compare_cached_embeds_each_doc_once() -> None:
    class CountingEmbedder:
        def __init__(self) -> None:
            self.calls = 0
            self.texts = 0

        def embed(self, texts: list[str]) -> list[list[float]]:
            self.calls += 1
            self.texts += len(texts)
            # Distinct orthogonal-ish vectors by length of text.
            out: list[list[float]] = []
            for t in texts:
                out.append([float(len(t)), 1.0])
            return out

    emb = CountingEmbedder()
    chat = FakeChat(reply='{"verdict": "different"}')
    svc = EmbeddingNearDedup(
        emb,
        chat,
        EmbeddingDedupConfig(same_threshold=0.99, borderline_low=0.01),
    )
    # Three docs → three unique embeds; two pairs share doc "a".
    pairs = [
        TextPair("a", "b", "aa", "bbb"),
        TextPair("a", "c", "aa", "cccc"),
    ]
    result = svc.compare_cached(pairs)
    assert emb.calls == 1
    assert emb.texts == 3
    assert result.docs_embedded == 3
    assert result.pairs_scored == 2


def test_compare_cached_above_same_threshold_no_llm() -> None:
    class FixedEmbedder:
        def embed(self, texts: list[str]) -> list[list[float]]:
            return [[1.0, 0.0] for _ in texts]

    chat = FakeChat(reply='{"verdict": "different"}')
    svc = EmbeddingNearDedup(
        FixedEmbedder(),
        chat,
        EmbeddingDedupConfig(same_threshold=0.9, borderline_low=0.7),
    )
    result = svc.compare_cached(
        [TextPair("a", "b", "left", "right")]
    )
    assert result.same_count == 1
    assert result.llm_calls == 0
    assert result.decisions[0].source == "cosine"
    assert chat.calls == []


def test_compare_cached_below_borderline_no_llm() -> None:
    class ByTextEmbedder:
        def embed(self, texts: list[str]) -> list[list[float]]:
            # Cosine of (1,0) and (0,1) = 0.
            return [
                [1.0, 0.0] if t == "left text" else [0.0, 1.0] for t in texts
            ]

    chat = FakeChat(reply='{"verdict": "same"}')
    svc = EmbeddingNearDedup(
        ByTextEmbedder(),
        chat,
        EmbeddingDedupConfig(same_threshold=0.9, borderline_low=0.7),
    )
    result = svc.compare_cached(
        [TextPair("a", "b", "left text", "right text")]
    )
    assert result.same_count == 0
    assert result.llm_calls == 0
    assert result.decisions[0].verdict == "different"
    assert chat.calls == []


def test_compare_cached_borderline_calls_llm_once() -> None:
    class FixedEmbedder:
        def embed(self, texts: list[str]) -> list[list[float]]:
            # All pairs get cosine ≈ 0.8 via fixed pair of vectors assigned by order.
            # compare_cached embeds sorted unique ids: a then b → (1,0) and (0.8,0.6).
            return [[1.0, 0.0], [0.8, 0.6]]

    chat = FakeChat(reply='{"verdict": "same"}')
    svc = EmbeddingNearDedup(
        FixedEmbedder(),
        chat,
        EmbeddingDedupConfig(same_threshold=0.9, borderline_low=0.7),
    )
    result = svc.compare_cached([TextPair("a", "b", "left", "right")])
    assert result.llm_calls == 1
    assert result.same_count == 1
    assert result.decisions[0].source == "llm"
    assert chat.calls[0][0] == DEFAULT_SYSTEM


def test_eligible_pairs_skip_same_source_bilingual_and_exact() -> None:
    records = [
        TextRecord("fa/doc.docx", "AR-A", "fa", "fa/doc.docx", "text a"),
        TextRecord("en/doc.docx", "AR-A", "en", "en/doc.docx", "text a en"),
        TextRecord("fa/other.docx", "AR-B", "fa", "fa/other.docx", "text b"),
        TextRecord("derived/a.pdf", "AR-B", "fa", "derived/a.pdf", "text b pdf"),
        TextRecord("fa/same.docx", "AR-C", "fa", "fa/same.docx", "same source left"),
        TextRecord("fa/same.docx::x", "AR-D", "fa", "fa/same.docx", "same source right"),
    ]
    exact = exact_pair_keys(
        [ExactGroup(("fa/other.docx", "derived/a.pdf"), ("AR-B",), "rendition")]
    )
    pairs = eligible_embedding_pairs(records, exact)
    keys = {(p.left, p.right) for p in pairs}
    assert ("fa/doc.docx", "en/doc.docx") not in keys  # bilingual
    assert ("fa/other.docx", "derived/a.pdf") not in keys  # exact
    assert ("fa/same.docx", "fa/same.docx::x") not in keys  # same source
    assert ("fa/doc.docx", "fa/other.docx") in keys
