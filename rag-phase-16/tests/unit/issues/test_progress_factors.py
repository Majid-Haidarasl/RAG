"""Spec 14.1 factor-based progress (issues/domain/progress.py)."""

from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from rag_core.issues.domain.model import (
    Issue,
    IssueStatus,
    ProgressPercentage,
    SubIssue,
)
from rag_core.issues.domain.progress import (
    DEFAULT_PROGRESS_WEIGHTS,
    KNOWLEDGE_TARGET,
    MAX_UNRESOLVED,
    ProgressConfig,
    ProgressEvidence,
    ProgressFactor,
    ProgressMethod,
    factor_progress,
)
from rag_core.rag.infrastructure.config import (
    load_settings,
    progress_config_from_settings,
    settings_from_dict,
)
from rag_core.shared_kernel.errors import InvariantError
from rag_core.shared_kernel.identifiers import DocumentId, IssueId, NodeIdentifier

pytestmark = pytest.mark.issues

ROOT = Path(__file__).resolve().parents[3]


def _issue(**kwargs: object) -> Issue:
    return Issue.create(IssueId("AR-ISS-090"), "Progress sample", NodeIdentifier("N-SW"), **kwargs)


def _sub(code: str, status: IssueStatus, pos: int, **kwargs: object) -> SubIssue:
    return SubIssue(IssueId(f"AR-ISS-090/{code}"), code, status, pos, **kwargs)


def test_shipped_yaml_weights_match_domain_defaults() -> None:
    raw = yaml.safe_load((ROOT / "config" / "rag.yaml").read_text(encoding="utf-8"))
    progress = raw["issues"]["progress"]
    assert progress["weights"] == DEFAULT_PROGRESS_WEIGHTS
    assert progress["knowledge_target"] == KNOWLEDGE_TARGET
    assert progress["max_unresolved"] == MAX_UNRESOLVED
    assert set(progress["weights"]) == {f.value for f in ProgressFactor}
    assert progress_config_from_settings(load_settings(ROOT / "config" / "rag.yaml")) == ProgressConfig()


def test_default_weights_sum_to_one() -> None:
    assert sum(Decimal(str(w)) for w in DEFAULT_PROGRESS_WEIGHTS.values()) == Decimal("1.00")


def test_config_rejects_missing_unknown_or_negative_weights() -> None:
    weights = dict(DEFAULT_PROGRESS_WEIGHTS)
    weights.pop("review_approved")
    with pytest.raises(InvariantError, match="seven"):
        ProgressConfig(weights=weights)
    with pytest.raises(InvariantError, match="seven"):
        ProgressConfig(weights={**DEFAULT_PROGRESS_WEIGHTS, "luck": 0.1})
    with pytest.raises(InvariantError, match=">= 0"):
        ProgressConfig(weights={**DEFAULT_PROGRESS_WEIGHTS, "answer_proposed": -0.1})
    with pytest.raises(InvariantError, match="all be zero"):
        ProgressConfig(weights=dict.fromkeys(DEFAULT_PROGRESS_WEIGHTS, 0))
    with pytest.raises(InvariantError, match="unknown keys"):
        settings_from_dict({"issues": {"progress": {"bogus": 1}}})


def test_resolved_is_100_and_explicit_overrides_factors() -> None:
    resolved = _issue(status=IssueStatus.RESOLVED)
    out = factor_progress(resolved)
    assert out.method is ProgressMethod.RESOLVED and out.progress.value == 100
    explicit = _issue(explicit_progress=ProgressPercentage.from_int(62))
    out = factor_progress(explicit, ProgressEvidence(answer_proposed=True, review_approved=True))
    assert out.method is ProgressMethod.EXPLICIT and out.progress.value == 62


def test_fresh_issue_without_evidence_is_zero() -> None:
    out = factor_progress(_issue())
    assert out.method is ProgressMethod.FACTORS
    assert out.progress.value == Decimal("0.00")
    applicable = {f.factor for f in out.factors if f.applicable}
    # Research and sub-issue resolution do not apply here.
    assert ProgressFactor.RESEARCH_COMPLETE not in applicable
    assert ProgressFactor.SUBISSUE_RESOLUTION not in applicable
    assert out.stage == "new"


def test_leaf_issue_formula_is_stable() -> None:
    # Applicable weights: 0.10 + 0.15 + 0.10 + 0.20 + 0.10 (research) + 0.10 = 0.75.
    issue = _issue(status=IssueStatus.TRIAGED, related_documents=(DocumentId("AR-SW-022"),))
    evidence = ProgressEvidence(
        executor_mapped=True,
        answer_proposed=True,
        research_required=True,
        research_completed=False,
    )
    out = factor_progress(issue, evidence)
    # knowledge 1/3*0.15 = 0.05; executor 0.10; answer 0.20 → 0.35 / 0.75 = 46.67%.
    assert out.progress.value == Decimal("46.67")
    assert factor_progress(issue, evidence) == out  # deterministic
    assert out.stage == "solution_proposed"


def test_subissues_feed_definition_and_resolution_factors() -> None:
    issue = _issue(status=IssueStatus.IN_PROGRESS)
    issue.add_subissue(_sub("HW", IssueStatus.RESOLVED, 1, executors=("EXE-01",)))
    issue.add_subissue(_sub("WIN", IssueStatus.IN_PROGRESS, 2))
    out = factor_progress(issue)
    scores = {f.factor: f.score for f in out.factors}
    assert scores[ProgressFactor.SUBISSUES_DEFINED] == 1
    assert scores[ProgressFactor.EXECUTOR_MAPPED] == 1
    assert scores[ProgressFactor.SUBISSUE_RESOLUTION] == Decimal("0.5")
    # (0.10 + 0.10 + 0.25*0.5) / (0.10+0.15+0.10+0.20+0.25+0.10) = 0.325 / 0.90 = 36.11%.
    assert out.progress.value == Decimal("36.11")
    assert out.stage == "in_progress"


def test_all_factors_met_but_unresolved_is_capped() -> None:
    issue = _issue(status=IssueStatus.IN_PROGRESS)
    issue.add_subissue(_sub("HW", IssueStatus.RESOLVED, 1, executors=("EXE-01",)))
    evidence = ProgressEvidence(
        supporting_knowledge=5,
        answer_proposed=True,
        research_required=True,
        research_completed=True,
        review_approved=True,
    )
    assert factor_progress(issue, evidence).progress.value == MAX_UNRESOLVED


def test_stage_labels_map_spec_sample_statuses_without_new_states() -> None:
    triaged = _issue(status=IssueStatus.TRIAGED)
    assert factor_progress(triaged).stage == "analysing"
    assert factor_progress(triaged, ProgressEvidence(supporting_knowledge=1)).stage == "knowledge_identified"
    assert factor_progress(triaged, ProgressEvidence(executor_mapped=True)).stage == "executor_identified"
    assert factor_progress(_issue(status=IssueStatus.CLOSED)).stage == "archived"
    assert factor_progress(_issue(status=IssueStatus.RESOLVED)).stage == "resolved"
    # The label never changes the status.
    assert triaged.status is IssueStatus.TRIAGED


def test_phase7_rollup_is_unchanged() -> None:
    issue = _issue(status=IssueStatus.IN_PROGRESS)
    issue.add_subissue(_sub("HW", IssueStatus.RESOLVED, 1))
    issue.add_subissue(_sub("WIN", IssueStatus.IN_PROGRESS, 2))
    assert issue.progress().value == Decimal("50.00")
