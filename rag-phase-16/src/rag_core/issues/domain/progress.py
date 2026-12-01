"""Factor-based issue progress (spec 14.1).

``Issue.progress()`` stays the Phase 7 sub-issue roll-up used by the closure
rules. This module adds the spec 14.1 estimate for the case where no recorded
(explicit) progress exists:

* resolved / closed → 100 (unchanged rule);
* ``explicit_progress`` set → that value (override, unchanged rule);
* otherwise a weighted mean of seven factors, each scored in [0, 1]:

  ===================== ==============================================
  factor                score
  ===================== ==============================================
  subissues_defined     1 when the issue has sub-issues, else 0
  knowledge_support     min(1, supporting knowledge / knowledge_target)
  executor_mapped       1 when an executor is mapped, else 0
  answer_proposed       1 when an answer or solution is proposed
  research_complete     1 when required research is done (only counted
                        when research is required)
  subissue_resolution   mean sub-issue progress / 100 (only counted when
                        sub-issues exist)
  review_approved       1 when review / approval is recorded
  ===================== ==============================================

  Factors that do not apply are left out of the denominator. The weights and
  ``knowledge_target`` come from ``config/rag.yaml`` ``issues.progress``; the
  constants below are the fallback and must match that file. An unresolved
  issue is capped at ``max_unresolved`` so 100 keeps meaning "resolved".

Deterministic and offline: no model is called. Evidence that the issue
aggregate does not hold (retrieved knowledge, a proposed answer, research,
review) is passed in as ``ProgressEvidence`` by the caller.

``stage`` is a read-only label that maps the spec 14.1 sample statuses onto
the existing seven states plus these factors. It is not a second state
machine and never changes ``Issue.status``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from rag_core.issues.domain.model import Issue, ProgressPercentage
from rag_core.issues.domain.status import IssueStatus
from rag_core.shared_kernel.errors import InvariantError

__all__ = [
    "DEFAULT_PROGRESS_WEIGHTS",
    "KNOWLEDGE_TARGET",
    "MAX_UNRESOLVED",
    "FactorScore",
    "ProgressBreakdown",
    "ProgressConfig",
    "ProgressEvidence",
    "ProgressFactor",
    "ProgressMethod",
    "factor_progress",
]


class ProgressFactor(StrEnum):
    SUBISSUES_DEFINED = "subissues_defined"
    KNOWLEDGE_SUPPORT = "knowledge_support"
    EXECUTOR_MAPPED = "executor_mapped"
    ANSWER_PROPOSED = "answer_proposed"
    RESEARCH_COMPLETE = "research_complete"
    SUBISSUE_RESOLUTION = "subissue_resolution"
    REVIEW_APPROVED = "review_approved"


class ProgressMethod(StrEnum):
    RESOLVED = "resolved"
    EXPLICIT = "explicit"
    FACTORS = "factors"


# Fallback defaults; must match ``config/rag.yaml`` ``issues.progress``.
DEFAULT_PROGRESS_WEIGHTS: dict[str, float] = {
    ProgressFactor.SUBISSUES_DEFINED.value: 0.10,
    ProgressFactor.KNOWLEDGE_SUPPORT.value: 0.15,
    ProgressFactor.EXECUTOR_MAPPED.value: 0.10,
    ProgressFactor.ANSWER_PROPOSED.value: 0.20,
    ProgressFactor.RESEARCH_COMPLETE.value: 0.10,
    ProgressFactor.SUBISSUE_RESOLUTION.value: 0.25,
    ProgressFactor.REVIEW_APPROVED.value: 0.10,
}
KNOWLEDGE_TARGET = 3
MAX_UNRESOLVED = 99

_RESOLVED_LIKE = {IssueStatus.RESOLVED, IssueStatus.CLOSED}
_CENT = Decimal("0.01")


@dataclass(frozen=True)
class ProgressConfig:
    weights: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_PROGRESS_WEIGHTS)
    )
    knowledge_target: int = KNOWLEDGE_TARGET
    max_unresolved: int = MAX_UNRESOLVED

    def __post_init__(self) -> None:
        expected = {f.value for f in ProgressFactor}
        names = set(self.weights)
        if names != expected:
            missing = ", ".join(sorted(expected - names)) or "-"
            extra = ", ".join(sorted(names - expected)) or "-"
            raise InvariantError(
                f"progress weights must name the seven 14.1 factors (missing {missing}; unknown {extra})"
            )
        for name, value in self.weights.items():
            if not isinstance(value, int | float) or isinstance(value, bool) or value < 0:
                raise InvariantError(f"progress weight {name!r} must be a number >= 0")
        if sum(self.weights.values()) <= 0:
            raise InvariantError("progress weights cannot all be zero")
        if self.knowledge_target < 1:
            raise InvariantError("progress knowledge_target must be >= 1")
        if not 0 <= self.max_unresolved <= 100:
            raise InvariantError("progress max_unresolved must be in [0, 100]")

    def weight(self, factor: ProgressFactor) -> Decimal:
        return Decimal(str(self.weights[factor.value]))


@dataclass(frozen=True)
class ProgressEvidence:
    """Facts from outside the issue aggregate. Unknown means "not yet"."""

    supporting_knowledge: int = 0
    executor_mapped: bool = False
    answer_proposed: bool = False
    research_required: bool = False
    research_completed: bool = False
    review_approved: bool = False

    def __post_init__(self) -> None:
        if self.supporting_knowledge < 0:
            raise InvariantError("supporting_knowledge cannot be negative")


@dataclass(frozen=True)
class FactorScore:
    factor: ProgressFactor
    applicable: bool
    score: Decimal
    weight: Decimal


@dataclass(frozen=True)
class ProgressBreakdown:
    issue_id: str
    method: ProgressMethod
    progress: ProgressPercentage
    factors: tuple[FactorScore, ...] = ()
    stage: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "issue_id": self.issue_id,
            "method": self.method.value,
            "progress": str(self.progress.value),
            "stage": self.stage,
            "factors": [
                {
                    "factor": f.factor.value,
                    "applicable": f.applicable,
                    "score": str(f.score),
                    "weight": str(f.weight),
                }
                for f in self.factors
            ],
        }


def _knowledge_count(issue: Issue, evidence: ProgressEvidence) -> int:
    documents = {str(d) for d in issue.related_documents}
    for sub in issue.subissues:
        documents.update(str(d) for d in sub.related_documents)
    return max(evidence.supporting_knowledge, len(documents))


def _executor_mapped(issue: Issue, evidence: ProgressEvidence) -> bool:
    return evidence.executor_mapped or any(s.executors for s in issue.subissues)


def _subissue_mean(issue: Issue) -> Decimal:
    total = sum((s.progress().value for s in issue.subissues), Decimal(0))
    return total / Decimal(len(issue.subissues)) / Decimal(100)


def _one(flag: bool) -> Decimal:
    return Decimal(1) if flag else Decimal(0)


def _scores(
    issue: Issue, evidence: ProgressEvidence, config: ProgressConfig
) -> tuple[FactorScore, ...]:
    knowledge = min(
        Decimal(1), Decimal(_knowledge_count(issue, evidence)) / Decimal(config.knowledge_target)
    )
    has_subs = bool(issue.subissues)
    rows = [
        (ProgressFactor.SUBISSUES_DEFINED, True, _one(has_subs)),
        (ProgressFactor.KNOWLEDGE_SUPPORT, True, knowledge),
        (ProgressFactor.EXECUTOR_MAPPED, True, _one(_executor_mapped(issue, evidence))),
        (ProgressFactor.ANSWER_PROPOSED, True, _one(evidence.answer_proposed)),
        (
            ProgressFactor.RESEARCH_COMPLETE,
            evidence.research_required,
            _one(evidence.research_completed),
        ),
        (
            ProgressFactor.SUBISSUE_RESOLUTION,
            has_subs,
            _subissue_mean(issue) if has_subs else Decimal(0),
        ),
        (ProgressFactor.REVIEW_APPROVED, True, _one(evidence.review_approved)),
    ]
    return tuple(
        FactorScore(factor, applicable, score.quantize(Decimal("0.0001")), config.weight(factor))
        for factor, applicable, score in rows
    )


def _stage(issue: Issue, evidence: ProgressEvidence, scores: tuple[FactorScore, ...]) -> str:
    """Spec 14.1 sample status as a label over the existing state + factors."""
    status = issue.status
    if status is IssueStatus.CLOSED:
        return "archived"
    if status is IssueStatus.RESOLVED:
        return "resolved"
    if status is IssueStatus.BLOCKED:
        return "awaiting_decision" if issue.is_reserved_decision else "unresolved"
    if status is IssueStatus.IN_PROGRESS:
        return "in_progress"
    if status is IssueStatus.OPEN:
        return "new"
    # triaged / reopened: the three spec stages differ only by evidence.
    by_factor = {s.factor: s.score for s in scores}
    if evidence.answer_proposed:
        return "solution_proposed"
    if by_factor[ProgressFactor.EXECUTOR_MAPPED] > 0:
        return "executor_identified"
    if by_factor[ProgressFactor.KNOWLEDGE_SUPPORT] > 0:
        return "knowledge_identified"
    return "analysing"


def factor_progress(
    issue: Issue,
    evidence: ProgressEvidence | None = None,
    config: ProgressConfig | None = None,
) -> ProgressBreakdown:
    """Spec 14.1 progress: resolved → 100, explicit override, else weighted factors."""
    evidence = evidence or ProgressEvidence()
    config = config or ProgressConfig()
    scores = _scores(issue, evidence, config)
    stage = _stage(issue, evidence, scores)
    issue_id = str(issue.identifier)
    if issue.status in _RESOLVED_LIKE:
        return ProgressBreakdown(
            issue_id, ProgressMethod.RESOLVED, ProgressPercentage.from_int(100), scores, stage
        )
    if issue.explicit_progress is not None:
        return ProgressBreakdown(
            issue_id, ProgressMethod.EXPLICIT, issue.explicit_progress, scores, stage
        )
    applicable = [s for s in scores if s.applicable]
    denominator = sum((s.weight for s in applicable), Decimal(0))
    if denominator == 0:
        value = Decimal(0)
    else:
        numerator = sum((s.weight * s.score for s in applicable), Decimal(0))
        value = numerator / denominator * Decimal(100)
    value = min(value, Decimal(config.max_unresolved)).quantize(_CENT, rounding=ROUND_HALF_UP)
    return ProgressBreakdown(
        issue_id, ProgressMethod.FACTORS, ProgressPercentage(value), scores, stage
    )
