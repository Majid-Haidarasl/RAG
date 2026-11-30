"""Embedding near-dedup wiring from config (fakes only; no live Ollama)."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from rag_core.knowledge.domain.embedding_dedup import EmbeddingNearDedup
from rag_core.knowledge.infrastructure.prompt_yaml import load_embedding_dedup_prompt
from rag_core.rag.infrastructure.config import (
    EmbeddingDedupSettings,
    KnowledgeSettings,
    RagSettings,
)
from rag_core.rag.infrastructure.embedding_dedup_factory import (
    resolve_embedding_near_dedup,
)
from rag_core.rag.infrastructure.ollama import OllamaError

pytestmark = pytest.mark.rag

REPO = Path(__file__).resolve().parents[3]
EMBED = "bge-m3:latest"
CHAT = "qwen3:8b"


def _settings(*, enabled: bool) -> RagSettings:
    return RagSettings(
        knowledge=KnowledgeSettings(
            embedding_dedup=EmbeddingDedupSettings(enabled=enabled)
        )
    )


class _ReachableClient:
    def __init__(self, names: list[str] | None = None) -> None:
        self._names = names if names is not None else [EMBED, CHAT]

    def model_names(self, timeout: float = 10.0) -> list[str]:
        return list(self._names)


class _UnreachableClient:
    def model_names(self, timeout: float = 10.0) -> list[str]:
        raise OllamaError("connection refused")


def test_resolve_embedding_dedup_disabled() -> None:
    wiring = resolve_embedding_near_dedup(
        _settings(enabled=False), REPO, client=_ReachableClient()
    )
    assert wiring.enabled is False
    assert wiring.service is None


def test_resolve_embedding_dedup_enabled_and_available() -> None:
    wiring = resolve_embedding_near_dedup(
        _settings(enabled=True), REPO, client=_ReachableClient()
    )
    prompt = load_embedding_dedup_prompt(
        REPO / "config" / "prompts" / "knowledge", "knowledge.embedding_dedup"
    )
    assert wiring.enabled is True
    assert isinstance(wiring.service, EmbeddingNearDedup)
    assert wiring.service.system == prompt.system
    assert wiring.prompt_id == "knowledge.embedding_dedup"
    assert wiring.prompt_version == "1.0.0"


def test_resolve_embedding_dedup_prompt_loaded_from_yaml() -> None:
    wiring = resolve_embedding_near_dedup(
        _settings(enabled=True), REPO, client=_ReachableClient()
    )
    prompt = load_embedding_dedup_prompt(
        REPO / "config" / "prompts" / "knowledge", "knowledge.embedding_dedup"
    )
    assert "verdict" in prompt.system
    assert wiring.service is not None
    assert wiring.service.system == prompt.system


def test_resolve_embedding_dedup_ollama_unreachable_warns_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        wiring = resolve_embedding_near_dedup(
            _settings(enabled=True), REPO, client=_UnreachableClient()
        )
    assert wiring.enabled is False
    assert wiring.service is None
    matches = [
        r
        for r in caplog.records
        if "Ollama is unreachable" in r.getMessage()
        and "embedding_dedup" in r.getMessage()
    ]
    assert len(matches) == 1


def test_resolve_embedding_dedup_missing_embed_model_warns_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        wiring = resolve_embedding_near_dedup(
            _settings(enabled=True),
            REPO,
            client=_ReachableClient(names=[CHAT]),
        )
    assert wiring.enabled is False
    matches = [r for r in caplog.records if "embedding model" in r.getMessage()]
    assert len(matches) == 1


def test_enabled_override_forces_on() -> None:
    wiring = resolve_embedding_near_dedup(
        _settings(enabled=False),
        REPO,
        client=_ReachableClient(),
        enabled_override=True,
    )
    assert wiring.enabled is True
    assert wiring.service is not None
