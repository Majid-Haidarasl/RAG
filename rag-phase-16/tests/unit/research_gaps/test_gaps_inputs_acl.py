"""Phase 12 ACL: shipped issues, IKE digest and project tracking -> gap inputs."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest

from rag_core.ike.domain.model import (
    IkeGraph,
    IkeRelation,
    RelationConfidence,
    RelationType,
)
from rag_core.projects.infrastructure.config import load_project_settings
from rag_core.projects.infrastructure.registry_json import JsonProjectRegistry
from rag_core.research_gaps.application.services import GapService
from rag_core.research_gaps.domain.model import (
    ConfidenceView,
    ConflictView,
    GapThresholds,
    JudgeScoreView,
    KnowledgeAgeView,
)
from rag_core.research_gaps.domain.rules import GapRuleBook
from rag_core.research_gaps.infrastructure.inputs_acl import (
    build_inputs,
    confidence_views,
    conflict_views,
    ike_items,
    judge_score_views,
    knowledge_age_views,
    subissue_views,
)
from rag_core.research_gaps.infrastructure.quality_sources import (
    load_confidences,
    load_judge_scores,
    load_quality_gap_payload,
)
from rag_core.shared_kernel.identifiers import NodeIdentifier
from tests.fixtures.issues.seed import seed_issues
from tests.fixtures.knowledge.factories import item as knowledge_item
from tests.fixtures.projects.samples import CONFIG, PROJECTS_DIR

pytestmark = [pytest.mark.research_gaps]

AS_OF = date(2026, 11, 30)


@dataclass(frozen=True)
class _Item:
    item_id: str
    lead: str | None
    lacks: tuple


@dataclass(frozen=True)
class _Digest:
    items: tuple


DIGEST = _Digest(
    (
        _Item(
            "AR-ISS-024/HW",
            "EX-SAEED-AKBARI",
            (("AR-HW-013", "not found"), ("AR-HW-013", "dup")),
        ),
        _Item("AR-ISS-024/WIN", None, (("AR-SW-019", "weak"),)),
        _Item("AR-ISS-024/WEB", "EX-NAZANIN-FARAHANI", ()),
    )
)


def test_ike_items_deduplicates_lack_targets() -> None:
    items = ike_items(DIGEST)
    assert items["AR-ISS-024/HW"] == ("EX-SAEED-AKBARI", ("AR-HW-013",))
    assert items["AR-ISS-024/WIN"] == ("", ("AR-SW-019",))
    assert ike_items(None) == {}


def test_subissue_views_of_the_shipped_case() -> None:
    views = {v.item_id: v for v in subissue_views(seed_issues(), ike_items(DIGEST))}
    assert set(views) == {
        "AR-ISS-024/HW",
        "AR-ISS-024/WIN",
        "AR-ISS-024/WEB",
        "AR-ISS-024/LEG",
    }
    win = views["AR-ISS-024/WIN"]
    assert (
        win.status == "blocked"
        and win.depends_on == ("AR-ISS-024/HW",)
        and win.lacks == ("AR-SW-019",)
    )
    assert (
        views["AR-ISS-024/HW"].owner_node == "N-HW-REP"
        and views["AR-ISS-024/HW"].executors
    )


def test_shipped_gaps_with_a_sample_digest() -> None:
    reg = JsonProjectRegistry(PROJECTS_DIR).load()
    report = GapService().detect(build_inputs(reg, seed_issues(), ike_items(DIGEST)))
    by_rule = report.by_rule()
    assert (
        by_rule["RG"] == 2
        and by_rule["DEP"] == 2
        and by_rule["CH"] == 3
        and by_rule["SC"] == 3
    )
    assert (
        by_rule["KL"] == 2
        and "EX" not in by_rule
        and "ST" not in by_rule
        and "EV" not in by_rule
    )
    assert {g.subject for g in report.gaps if g.rule == "DEP"} == {
        "AR-ISS-024/WIN",
        "AR-ISS-024/LEG",
    }
    assert report.count_by_issue() == {"AR-ISS-024": 4}
    assert "OD" not in by_rule and "CF" not in by_rule
    assert "JT" not in by_rule and "LC" not in by_rule


def test_gaps_without_ike_still_cover_registry_rules() -> None:
    reg = JsonProjectRegistry(PROJECTS_DIR).load()
    report = GapService().detect(build_inputs(reg, seed_issues(), None))
    assert "KL" not in report.by_rule() and report.by_rule()["RG"] == 2
    assert len(report.gaps) == 10


def test_build_inputs_carries_thresholds_from_config() -> None:
    pset = load_project_settings(CONFIG)
    reg = JsonProjectRegistry(PROJECTS_DIR).load()
    inputs = build_inputs(
        reg,
        seed_issues(),
        thresholds=pset.gap_thresholds,
        as_of=pset.as_of,
    )
    assert inputs.thresholds.outdated_days == 365
    assert inputs.thresholds.confidence_min == pytest.approx(0.45)
    assert inputs.thresholds.judge_min_total == pset.gap_thresholds.judge_min_total
    assert inputs.as_of == date(2026, 11, 30)


def test_od_fires_through_build_inputs_above_threshold() -> None:
    pset = load_project_settings(CONFIG)
    reg = JsonProjectRegistry(PROJECTS_DIR).load()
    ages = knowledge_age_views(
        [knowledge_item(doc="AR-HW-012", on=date(2024, 10, 1))],
        as_of=AS_OF,
    )
    assert ages and ages[0].age_days > pset.gap_thresholds.outdated_days
    report = GapService(GapRuleBook(pset.gap_rules)).detect(
        build_inputs(
            reg,
            seed_issues(),
            as_of=AS_OF,
            thresholds=pset.gap_thresholds,
            knowledge_ages=ages,
        )
    )
    assert "OD:AR-HW-012" in {g.gap_id for g in report.gaps}


def test_od_does_not_fire_below_threshold() -> None:
    thresholds = GapThresholds(outdated_days=365, judge_min_total=18)
    reg = JsonProjectRegistry(PROJECTS_DIR).load()
    ages = (
        KnowledgeAgeView("AR-HW-012", age_days=10),
        KnowledgeAgeView("AR-HW-015", age_days=365),
    )
    report = GapService().detect(
        build_inputs(
            reg,
            seed_issues(),
            as_of=AS_OF,
            thresholds=thresholds,
            knowledge_ages=ages,
        )
    )
    assert "OD" not in report.by_rule()


def test_cf_fires_through_build_inputs_from_ike_conflicts() -> None:
    pset = load_project_settings(CONFIG)
    reg = JsonProjectRegistry(PROJECTS_DIR).load()
    graph = IkeGraph(NodeIdentifier("N-HW-REP"))
    graph.add(
        IkeRelation(
            "AR-HW-012",
            "AR-HW-015",
            RelationType.CONFLICTS,
            RelationConfidence(0.9),
            "contradicting RAM limits",
        )
    )
    conflicts = conflict_views(graph)
    assert conflicts == (
        ConflictView(
            "AR-HW-012|AR-HW-015",
            ("AR-HW-012", "AR-HW-015"),
            detail="contradicting RAM limits",
        ),
    )
    report = GapService(GapRuleBook(pset.gap_rules)).detect(
        build_inputs(
            reg,
            seed_issues(),
            as_of=AS_OF,
            thresholds=pset.gap_thresholds,
            conflicts=conflicts,
        )
    )
    assert "CF:AR-HW-012|AR-HW-015" in {g.gap_id for g in report.gaps}


def test_cf_fires_from_builder_emitted_conflicts() -> None:
    """CONFLICTS from IkeGraphBuilder → conflict_views → CF gap (real wiring)."""
    from rag_core.ike.domain.builder import IkeGraphBuilder
    from tests.fixtures.ike.samples import sample_issue, sample_referrals

    pset = load_project_settings(CONFIG)
    reg = JsonProjectRegistry(PROJECTS_DIR).load()
    graph = IkeGraphBuilder().build(
        sample_issue(),
        sample_referrals(),
        conflict_pairs=[("AR-HW-012", "AR-HW-015", "contradicting RAM limits")],
    )
    assert any(r.relation_type is RelationType.CONFLICTS for r in graph.relations)
    report = GapService(GapRuleBook(pset.gap_rules)).detect(
        build_inputs(
            reg,
            seed_issues(),
            as_of=AS_OF,
            thresholds=pset.gap_thresholds,
            conflicts=conflict_views(graph),
        )
    )
    assert "CF:AR-HW-012|AR-HW-015" in {g.gap_id for g in report.gaps}


def test_jt_fires_through_build_inputs_below_rubric_accept_total() -> None:
    pset = load_project_settings(CONFIG)
    reg = JsonProjectRegistry(PROJECTS_DIR).load()
    scores = judge_score_views(
        [
            {"case_id": "qa:good", "total": 19, "out_of": 20, "origin": "phase8-live"},
            {"case_id": "qa:weak", "total": 17, "out_of": 20, "origin": "phase8-live"},
            {
                "case_id": "qa:neg",
                "total": 5,
                "out_of": 20,
                "origin": "negative:phase8",
            },
        ]
    )
    assert {s.subject for s in scores} == {"qa:good", "qa:weak"}
    report = GapService(GapRuleBook(pset.gap_rules)).detect(
        build_inputs(
            reg,
            seed_issues(),
            as_of=AS_OF,
            thresholds=pset.gap_thresholds,
            judge_scores=scores,
        )
    )
    assert {g.gap_id for g in report.gaps if g.rule == "JT"} == {"JT:qa:weak"}


def test_jt_does_not_fire_at_or_above_threshold() -> None:
    thresholds = GapThresholds(judge_min_total=18, judge_out_of=20)
    reg = JsonProjectRegistry(PROJECTS_DIR).load()
    report = GapService().detect(
        build_inputs(
            reg,
            seed_issues(),
            thresholds=thresholds,
            judge_scores=(JudgeScoreView("qa:ok", 18), JudgeScoreView("qa:great", 20)),
        )
    )
    assert "JT" not in report.by_rule()


def test_lc_fires_through_build_inputs_below_confidence_min() -> None:
    pset = load_project_settings(CONFIG)
    reg = JsonProjectRegistry(PROJECTS_DIR).load()
    confs = confidence_views(
        [
            {"id": "qa:strong", "confidence": 0.80, "node": "N-CEO"},
            {"id": "qa:weak", "confidence": 0.30, "node": "N-HW-REP"},
            {"id": "qa:null", "confidence": None},
        ]
    )
    assert confs == (
        ConfidenceView("qa:strong", 0.80, nodes=("N-CEO",)),
        ConfidenceView("qa:weak", 0.30, nodes=("N-HW-REP",)),
    )
    report = GapService(GapRuleBook(pset.gap_rules)).detect(
        build_inputs(
            reg,
            seed_issues(),
            as_of=AS_OF,
            thresholds=pset.gap_thresholds,
            confidences=confs,
        )
    )
    assert {g.gap_id for g in report.gaps if g.rule == "LC"} == {"LC:qa:weak"}


def test_lc_does_not_fire_at_or_above_floor() -> None:
    thresholds = GapThresholds(confidence_min=0.45, judge_min_total=18)
    reg = JsonProjectRegistry(PROJECTS_DIR).load()
    report = GapService().detect(
        build_inputs(
            reg,
            seed_issues(),
            thresholds=thresholds,
            confidences=(
                ConfidenceView("qa:ok", 0.45),
                ConfidenceView("qa:high", 0.90),
            ),
        )
    )
    assert "LC" not in report.by_rule()


def test_missing_phase8_and_phase10_files_yield_empty_jt_lc(tmp_path: Path) -> None:
    empty = tmp_path / "missing"
    assert load_judge_scores(empty) == ()
    assert load_confidences(empty) == ()
    payload = load_quality_gap_payload(
        root=tmp_path,
        as_of=AS_OF,
        knowledge_items=(),
        ike_graph=None,
        phase10_dir=empty,
        phase8_dir=empty,
    )
    assert payload.judge_scores == () and payload.confidences == ()
    assert payload.knowledge_ages == () and payload.conflicts == ()
