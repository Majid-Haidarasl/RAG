"""Compose ``knowledge.embedding_dedup`` settings into EmbeddingNearDedup wiring."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from rag_core.knowledge.domain.embedding_dedup import (
    EmbeddingDedupConfig,
    EmbeddingNearDedup,
)
from rag_core.knowledge.infrastructure.prompt_yaml import load_embedding_dedup_prompt
from rag_core.rag.infrastructure.config import RagSettings
from rag_core.rag.infrastructure.ollama import (
    OllamaChatModel,
    OllamaClient,
    OllamaEmbedder,
    OllamaError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmbeddingNearDedupWiring:
    """Ready-to-run embedding near-dedup service, or disabled."""

    enabled: bool
    service: EmbeddingNearDedup | None
    prompt_id: str
    prompt_version: str

    @classmethod
    def disabled(cls) -> EmbeddingNearDedupWiring:
        return cls(enabled=False, service=None, prompt_id="", prompt_version="")


def resolve_embedding_near_dedup(
    settings: RagSettings,
    repo_root: Path,
    *,
    client: OllamaClient | None = None,
    enabled_override: bool | None = None,
) -> EmbeddingNearDedupWiring:
    """Build embedding near-dedup from config. Never raises for missing Ollama."""
    cfg = settings.knowledge.embedding_dedup
    enabled = cfg.enabled if enabled_override is None else enabled_override
    if not enabled:
        return EmbeddingNearDedupWiring.disabled()

    try:
        ollama = client or OllamaClient(
            settings.ollama.base_url,
            timeout_s=settings.ollama.generate_timeout_s,
            retries=settings.ollama.retries,
        )
        names = ollama.model_names(
            timeout=max(5.0, settings.ollama.connect_timeout_s)
        )
        embed_model = settings.embedding.model
        chat_model = settings.generation.model
        if not OllamaClient.has_model(names, embed_model):
            logger.warning(
                "knowledge.embedding_dedup.enabled is true but embedding model %s "
                "is not installed in Ollama; continuing without embedding near-dedup",
                embed_model,
            )
            return EmbeddingNearDedupWiring.disabled()
        if not OllamaClient.has_model(names, chat_model):
            logger.warning(
                "knowledge.embedding_dedup.enabled is true but chat model %s "
                "is not installed in Ollama; continuing without embedding near-dedup",
                chat_model,
            )
            return EmbeddingNearDedupWiring.disabled()
        prompt = load_embedding_dedup_prompt(
            Path(repo_root) / cfg.prompt_dir, cfg.prompt_id
        )
        if not prompt.system:
            logger.warning(
                "knowledge.embedding_dedup.enabled is true but prompt %s has empty "
                "system text; continuing without embedding near-dedup",
                cfg.prompt_id,
            )
            return EmbeddingNearDedupWiring.disabled()
        embedder = OllamaEmbedder(
            ollama,
            embed_model,
            settings.embedding.batch_size,
            settings.embedding.num_ctx,
            settings.ollama.keep_alive,
            settings.ollama.embed_timeout_s,
        )
        chat = OllamaChatModel(
            ollama,
            chat_model,
            dict(settings.generation.options),
            settings.generation.think,
            settings.ollama.keep_alive,
            settings.ollama.generate_timeout_s,
        )
        service = EmbeddingNearDedup(
            embedder=embedder,
            chat=chat,
            config=EmbeddingDedupConfig(
                same_threshold=cfg.same_threshold,
                borderline_low=cfg.borderline_low,
            ),
            system=prompt.system,
        )
    except OllamaError as exc:
        logger.warning(
            "knowledge.embedding_dedup.enabled is true but Ollama is unreachable "
            "(%s); continuing without embedding near-dedup",
            exc,
        )
        return EmbeddingNearDedupWiring.disabled()

    return EmbeddingNearDedupWiring(
        enabled=True,
        service=service,
        prompt_id=prompt.prompt_id,
        prompt_version=prompt.version,
    )
