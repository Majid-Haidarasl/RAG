"""Compose ``PromoteAnswer`` from loaded rubric + optional config override."""

from __future__ import annotations

from pathlib import Path

from rag_core.judging.domain.ports import CaseJudge
from rag_core.judging.infrastructure.prompt_yaml import load_rubric
from rag_core.knowledge.domain.repositories import KnowledgeItemRepository
from rag_core.qa.application.promote import PromoteAnswer, PromoteConfig
from rag_core.rag.infrastructure.config import QaSettings


def rubric_path(repo_root: Path) -> Path:
    return repo_root / "config" / "prompts" / "judge" / "rubric.yaml"


def build_promote_answer(
    repository: KnowledgeItemRepository,
    *,
    repo_root: Path,
    qa_settings: QaSettings | None = None,
    judge: CaseJudge | None = None,
) -> PromoteAnswer:
    """Load ``rubric.yaml``, apply ``promote_min_judge_total`` override, inject judge."""
    settings = qa_settings or QaSettings()
    rubric = load_rubric(rubric_path(repo_root))
    config = PromoteConfig.from_rubric(
        rubric, override=settings.promote_min_judge_total
    )
    return PromoteAnswer(repository, config=config, judge=judge)
