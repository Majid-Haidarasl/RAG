"""Load ``config/rag.yaml`` into typed settings (PyYAML ``safe_load``)."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

from rag_core.issues.domain.comparison import (
    DUPLICATE_MIN_TEXT,
    DUPLICATE_SCORE,
    META_WEIGHT,
    META_WEIGHTS,
    RELATED_SCORE,
    SEMANTIC_COSINE_WEIGHT,
    SEMANTIC_META_WEIGHT,
    SEMANTIC_TEXT_WEIGHT,
    TEXT_WEIGHT,
    ComparisonConfig,
)
from rag_core.issues.domain.progress import (
    DEFAULT_PROGRESS_WEIGHTS,
    KNOWLEDGE_TARGET,
    MAX_UNRESOLVED,
    ProgressConfig,
)
from rag_core.rag.domain.retriever import RetrievalConfig
from rag_core.shared_kernel.errors import InvariantError


@dataclass(frozen=True)
class OllamaSettings:
    base_url: str = "http://localhost:11434"
    connect_timeout_s: float = 3.0
    embed_timeout_s: float = 120.0
    generate_timeout_s: float = 240.0
    keep_alive: str = "30m"
    retries: int = 1


@dataclass(frozen=True)
class EmbeddingSettings:
    model: str = "bge-m3:latest"
    dim: int = 1024
    batch_size: int = 16
    num_ctx: int = 8192


@dataclass(frozen=True)
class GenerationSettings:
    model: str = "qwen3:8b"
    think: bool = False
    options: dict[str, Any] = field(
        default_factory=lambda: {
            "temperature": 0.2,
            "top_p": 0.9,
            "seed": 42,
            "num_ctx": 8192,
            "num_predict": 1024,
        }
    )


@dataclass(frozen=True)
class ContextSettings:
    budget_tokens: int = 3500
    max_block_tokens: int = 900


@dataclass(frozen=True)
class RelatedRefsSettings:
    use_ike: bool = True

    def to_dict(self) -> dict[str, object]:
        return {"use_ike": self.use_ike}


@dataclass(frozen=True)
class QaSettings:
    prompt_dir: str = "config/prompts/qa"
    prompt_id: str = "qa.answer"
    evidence_min_vector: float = 0.45
    evidence_min_lexical: float = 3.0
    escalate_margin: float = 0.02
    promote_min_judge_total: int | None = None  # None → judge rubric accept_total
    related_refs: RelatedRefsSettings = field(default_factory=RelatedRefsSettings)

    def to_dict(self) -> dict[str, object]:
        return {
            "prompt_dir": self.prompt_dir,
            "prompt_id": self.prompt_id,
            "evidence_min_vector": self.evidence_min_vector,
            "evidence_min_lexical": self.evidence_min_lexical,
            "escalate_margin": self.escalate_margin,
            "promote_min_judge_total": self.promote_min_judge_total,
            "related_refs": self.related_refs.to_dict(),
        }


@dataclass(frozen=True)
class EmbeddingDedupSettings:
    enabled: bool = False
    same_threshold: float = 0.92
    borderline_low: float = 0.75
    prompt_dir: str = "config/prompts/knowledge"
    prompt_id: str = "knowledge.embedding_dedup"


@dataclass(frozen=True)
class KnowledgeSettings:
    embedding_dedup: EmbeddingDedupSettings = field(
        default_factory=EmbeddingDedupSettings
    )


@dataclass(frozen=True)
class IndexSettings:
    path: str = ".rag-index/phase-08.sqlite"


@dataclass(frozen=True)
class LvmIngestionSettings:
    enabled: bool = False
    dpi: int = 150
    prompt_dir: str = "config/prompts/lvm"
    prompt_id: str = "lvm.page_text"
    model_id: str = "lvm-qwen2.5vl-3b"
    keep_alive: str = "0"


@dataclass(frozen=True)
class IngestionSettings:
    lvm: LvmIngestionSettings = field(default_factory=LvmIngestionSettings)


@dataclass(frozen=True)
class IkeSettings:
    similar_issue_min_score: float = 0.25
    graph_path: str = "results/phase-09/ike-graph.json"


@dataclass(frozen=True)
class IssuesComparisonSettings:
    """Thresholds and score mix for ``IssueComparator`` (``issues.comparison``)."""

    duplicate_score: float = DUPLICATE_SCORE
    duplicate_min_text: float = DUPLICATE_MIN_TEXT
    related_score: float = RELATED_SCORE
    text_weight: float = TEXT_WEIGHT
    meta_weight: float = META_WEIGHT
    semantic_text_weight: float = SEMANTIC_TEXT_WEIGHT
    semantic_cosine_weight: float = SEMANTIC_COSINE_WEIGHT
    semantic_meta_weight: float = SEMANTIC_META_WEIGHT
    meta_weights: dict[str, float] = field(default_factory=lambda: dict(META_WEIGHTS))

    def to_comparison_config(self) -> ComparisonConfig:
        return ComparisonConfig(
            duplicate_score=self.duplicate_score,
            duplicate_min_text=self.duplicate_min_text,
            related_score=self.related_score,
            text_weight=self.text_weight,
            meta_weight=self.meta_weight,
            semantic_text_weight=self.semantic_text_weight,
            semantic_cosine_weight=self.semantic_cosine_weight,
            semantic_meta_weight=self.semantic_meta_weight,
            meta_weights=dict(self.meta_weights),
        )


@dataclass(frozen=True)
class IssuesProgressSettings:
    """Spec 14.1 factor weights for ``factor_progress`` (``issues.progress``)."""

    knowledge_target: int = KNOWLEDGE_TARGET
    max_unresolved: int = MAX_UNRESOLVED
    weights: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_PROGRESS_WEIGHTS)
    )

    def to_progress_config(self) -> ProgressConfig:
        return ProgressConfig(
            weights=dict(self.weights),
            knowledge_target=self.knowledge_target,
            max_unresolved=self.max_unresolved,
        )


@dataclass(frozen=True)
class IssuesSettings:
    comparison: IssuesComparisonSettings = field(
        default_factory=IssuesComparisonSettings
    )
    progress: IssuesProgressSettings = field(default_factory=IssuesProgressSettings)


@dataclass(frozen=True)
class RagSettings:
    config_version: str = "0.8.0"
    ollama: OllamaSettings = field(default_factory=OllamaSettings)
    embedding: EmbeddingSettings = field(default_factory=EmbeddingSettings)
    generation: GenerationSettings = field(default_factory=GenerationSettings)
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    context: ContextSettings = field(default_factory=ContextSettings)
    qa: QaSettings = field(default_factory=QaSettings)
    knowledge: KnowledgeSettings = field(default_factory=KnowledgeSettings)
    index: IndexSettings = field(default_factory=IndexSettings)
    ingestion: IngestionSettings = field(default_factory=IngestionSettings)
    ike: IkeSettings = field(default_factory=IkeSettings)
    issues: IssuesSettings = field(default_factory=IssuesSettings)


def _build(cls: type, data: dict[str, Any] | None, section: str) -> Any:
    # ``data or {}`` used to accept an empty list or string silently (Phase 15 finding D15-2).
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise InvariantError(f"config section {section!r} must be a mapping")
    known = {f.name for f in fields(cls)}
    unknown = sorted(set(data) - known)
    if unknown:
        raise InvariantError(f"unknown keys in {section!r}: {', '.join(unknown)}")
    return cls(**data)


def _build_ingestion(data: dict[str, Any] | None) -> IngestionSettings:
    if data is None:
        return IngestionSettings()
    if not isinstance(data, dict):
        raise InvariantError("config section 'ingestion' must be a mapping")
    unknown = sorted(set(data) - {"lvm"})
    if unknown:
        raise InvariantError(f"unknown keys in 'ingestion': {', '.join(unknown)}")
    return IngestionSettings(lvm=_build(LvmIngestionSettings, data.get("lvm"), "ingestion.lvm"))


def _build_knowledge(data: dict[str, Any] | None) -> KnowledgeSettings:
    if data is None:
        return KnowledgeSettings()
    if not isinstance(data, dict):
        raise InvariantError("config section 'knowledge' must be a mapping")
    unknown = sorted(set(data) - {"embedding_dedup"})
    if unknown:
        raise InvariantError(f"unknown keys in 'knowledge': {', '.join(unknown)}")
    return KnowledgeSettings(
        embedding_dedup=_build(
            EmbeddingDedupSettings, data.get("embedding_dedup"), "knowledge.embedding_dedup"
        )
    )


def _build_qa(data: dict[str, Any] | None) -> QaSettings:
    if data is None:
        return QaSettings()
    if not isinstance(data, dict):
        raise InvariantError("config section 'qa' must be a mapping")
    known = {f.name for f in fields(QaSettings)}
    unknown = sorted(set(data) - known)
    if unknown:
        raise InvariantError(f"unknown keys in 'qa': {', '.join(unknown)}")
    flat = {k: v for k, v in data.items() if k != "related_refs"}
    return QaSettings(
        **flat,
        related_refs=_build(
            RelatedRefsSettings, data.get("related_refs"), "qa.related_refs"
        ),
    )


def _build_issues(data: dict[str, Any] | None) -> IssuesSettings:
    if data is None:
        return IssuesSettings()
    if not isinstance(data, dict):
        raise InvariantError("config section 'issues' must be a mapping")
    unknown = sorted(set(data) - {"comparison", "progress"})
    if unknown:
        raise InvariantError(f"unknown keys in 'issues': {', '.join(unknown)}")
    comparison = _build(
        IssuesComparisonSettings, data.get("comparison"), "issues.comparison"
    )
    # Validate blend weights via ComparisonConfig (raises InvariantError).
    comparison.to_comparison_config()
    progress = _build(IssuesProgressSettings, data.get("progress"), "issues.progress")
    progress.to_progress_config()
    return IssuesSettings(comparison=comparison, progress=progress)


def comparison_config_from_settings(settings: RagSettings) -> ComparisonConfig:
    return settings.issues.comparison.to_comparison_config()


def progress_config_from_settings(settings: RagSettings) -> ProgressConfig:
    return settings.issues.progress.to_progress_config()


def settings_from_dict(data: dict[str, Any]) -> RagSettings:
    if not isinstance(data, dict):
        raise InvariantError("config/rag.yaml must be a mapping of sections")
    sections = {
        "ollama": OllamaSettings,
        "embedding": EmbeddingSettings,
        "generation": GenerationSettings,
        "retrieval": RetrievalConfig,
        "context": ContextSettings,
        "index": IndexSettings,
        "ike": IkeSettings,
    }
    unknown = sorted(
        set(data)
        - set(sections)
        - {"config_version", "ingestion", "knowledge", "qa", "issues"}
    )
    if unknown:
        raise InvariantError(f"unknown config sections: {', '.join(unknown)}")
    built = {name: _build(cls, data.get(name), name) for name, cls in sections.items()}
    return RagSettings(
        config_version=str(data.get("config_version", "0.8.0")),
        ingestion=_build_ingestion(data.get("ingestion")),
        knowledge=_build_knowledge(data.get("knowledge")),
        qa=_build_qa(data.get("qa")),
        issues=_build_issues(data.get("issues")),
        **built,
    )


def load_settings(path: Path) -> RagSettings:
    with Path(path).open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return settings_from_dict(data)
