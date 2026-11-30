"""Load OD/CF/JT/LC quality views for gap detection (shared by project/RFP checks).

File IO and corpus/IKE assembly stay here; domain rules only see plain views.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from rag_core.issues.domain.model import Issue
from rag_core.judging.infrastructure.results_files import latest_result, read_json
from rag_core.knowledge.domain.model import KnowledgeItem
from rag_core.qa.domain.model import RelatedRefs
from rag_core.research_gaps.domain.model import (
    ConfidenceView,
    ConflictView,
    JudgeScoreView,
    KnowledgeAgeView,
)
from rag_core.research_gaps.infrastructure.inputs_acl import (
    confidence_views,
    conflict_views,
    judge_score_views,
    knowledge_age_views,
)


@dataclass(frozen=True)
class QualityGapPayload:
    knowledge_ages: tuple[KnowledgeAgeView, ...] = ()
    conflicts: tuple[ConflictView, ...] = ()
    judge_scores: tuple[JudgeScoreView, ...] = ()
    confidences: tuple[ConfidenceView, ...] = ()


def _judge_rows_from_phase10(data: dict) -> list[dict]:
    """Prefer rule-judge key outputs; fall back to live results."""
    key = data.get("key_outputs_rule") or {}
    rows = key.get("results") if isinstance(key, dict) else None
    if isinstance(rows, list) and rows:
        return [r for r in rows if isinstance(r, dict)]
    live = data.get("live") or {}
    if isinstance(live, dict):
        live_rows = live.get("results")
        if isinstance(live_rows, list) and live_rows:
            return [r for r in live_rows if isinstance(r, dict)]
    return []


def _normalize_related(row: dict) -> dict:
    """Upgrade legacy ``related: [doc…]`` to the object shape used by ``QaAnswer``."""
    out = dict(row)
    out["related"] = RelatedRefs.from_raw(row.get("related")).to_dict()
    return out


def _answer_rows_from_phase8(data: dict) -> list[dict]:
    live = data.get("live") or {}
    if not isinstance(live, dict):
        return []
    answers = live.get("answers") or []
    if not isinstance(answers, list):
        return []
    return [_normalize_related(a) for a in answers if isinstance(a, dict)]


def load_judge_scores(
    phase10_dir: Path | None,
) -> tuple[JudgeScoreView, ...]:
    """Newest ``judge-check-*.json`` -> judge views; missing dir/file -> empty."""
    if phase10_dir is None:
        return ()
    path = latest_result(Path(phase10_dir), "judge-check-*.json")
    if path is None:
        return ()
    return judge_score_views(_judge_rows_from_phase10(read_json(path)))


def load_confidences(phase8_dir: Path | None) -> tuple[ConfidenceView, ...]:
    """Newest ``rag-demo-*.json`` live answers -> confidence views; missing -> empty."""
    if phase8_dir is None:
        return ()
    path = latest_result(Path(phase8_dir), "rag-demo-*.json")
    if path is None:
        return ()
    return confidence_views(_answer_rows_from_phase8(read_json(path)))


def load_quality_gap_payload(
    *,
    root: Path,
    as_of: date,
    knowledge_items: Sequence[KnowledgeItem] | Iterable[KnowledgeItem] | None = None,
    ike_graph: object | None = None,
    issues: Sequence[Issue] | Iterable[Issue] | None = None,
    phase10_dir: Path | None = None,
    phase8_dir: Path | None = None,
) -> QualityGapPayload:
    """Assemble OD/CF/JT/LC views. ``as_of`` is required (no ``date.today()``)."""
    root = Path(root)
    p10 = phase10_dir if phase10_dir is not None else root / "results" / "phase-10"
    p8 = phase8_dir if phase8_dir is not None else root / "results" / "phase-08"
    ages = (
        knowledge_age_views(knowledge_items, as_of=as_of, issues=issues)
        if knowledge_items is not None
        else ()
    )
    return QualityGapPayload(
        knowledge_ages=ages,
        conflicts=conflict_views(ike_graph),
        judge_scores=load_judge_scores(p10),
        confidences=load_confidences(p8),
    )
