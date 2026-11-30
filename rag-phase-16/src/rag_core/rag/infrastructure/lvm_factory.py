"""Compose ``ingestion.lvm`` settings into wiring for ``ingest_file``."""

from __future__ import annotations

import importlib.util
import logging
from dataclasses import dataclass
from pathlib import Path

from rag_core.ingestion.infrastructure.lvm_prompt import load_lvm_prompt
from rag_core.models.domain.ports import LvmPort
from rag_core.models.infrastructure.memory import InMemoryModelRegistry
from rag_core.rag.infrastructure.config import RagSettings
from rag_core.rag.infrastructure.ollama import (
    OllamaClient,
    OllamaError,
    OllamaLvmAdapter,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LvmIngestWiring:
    """Ready-to-pass kwargs for ``ingest_file`` LVM parameters."""

    enabled: bool
    lvm: LvmPort | None
    prompt: str
    dpi: int

    @classmethod
    def disabled(cls, dpi: int = 150) -> LvmIngestWiring:
        return cls(enabled=False, lvm=None, prompt="", dpi=dpi)


def _lvm_extras_available() -> bool:
    return (
        importlib.util.find_spec("PIL") is not None
        and importlib.util.find_spec("pypdfium2") is not None
    )


def resolve_lvm_ingest(
    settings: RagSettings,
    repo_root: Path,
    *,
    client: OllamaClient | None = None,
) -> LvmIngestWiring:
    """Build LVM wiring from config. Never raises for missing extras or Ollama."""
    cfg = settings.ingestion.lvm
    if not cfg.enabled:
        return LvmIngestWiring.disabled(dpi=cfg.dpi)

    if not _lvm_extras_available():
        logger.warning(
            "ingestion.lvm.enabled is true but optional extra rag-core[lvm] "
            "(Pillow, pypdfium2) is not installed; continuing without LVM"
        )
        return LvmIngestWiring.disabled(dpi=cfg.dpi)

    try:
        ollama = client or OllamaClient(
            settings.ollama.base_url,
            timeout_s=settings.ollama.generate_timeout_s,
            retries=settings.ollama.retries,
        )
        names = ollama.model_names(timeout=max(5.0, settings.ollama.connect_timeout_s))
        registry = InMemoryModelRegistry(
            path=Path(repo_root) / "config" / "model-registry.yaml"
        )
        entry = registry.get(cfg.model_id)
        ollama_name = entry.ollama_name
        if not OllamaClient.has_model(names, ollama_name):
            logger.warning(
                "ingestion.lvm.enabled is true but vision model %s is not installed "
                "in Ollama; continuing without LVM",
                ollama_name,
            )
            return LvmIngestWiring.disabled(dpi=cfg.dpi)
        adapter: LvmPort = OllamaLvmAdapter(
            ollama,
            model=ollama_name,
            keep_alive=cfg.keep_alive,
            timeout_s=settings.ollama.generate_timeout_s,
        )
        prompt = load_lvm_prompt(
            Path(repo_root) / cfg.prompt_dir, cfg.prompt_id
        ).task_prompt
    except OllamaError as exc:
        logger.warning(
            "ingestion.lvm.enabled is true but Ollama is unreachable (%s); "
            "continuing without LVM",
            exc,
        )
        return LvmIngestWiring.disabled(dpi=cfg.dpi)

    return LvmIngestWiring(
        enabled=True, lvm=adapter, prompt=prompt, dpi=cfg.dpi
    )
