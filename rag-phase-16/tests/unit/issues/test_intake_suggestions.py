"""Spec 12.1 steps 5, 6, 9: suggested category, priority and executors at intake."""

from __future__ import annotations

import pytest

from rag_core.executors.infrastructure.issues_acl import MatcherExecutorSuggester
from rag_core.issues.application.services import IssueService
from rag_core.issues.domain.model import Issue, IssueCategory, Priority, Severity
from rag_core.issues.domain.suggestions import IntakeSuggester
from rag_core.issues.infrastructure.memory import InMemoryIssueRepository
from rag_core.issues.infrastructure.registry_json import issue_from_sample
from rag_core.shared_kernel.identifiers import IssueId, NodeIdentifier
from tests.fixtures.executors.registry import shipped_executors
from tests.fixtures.issues.seed import org_directory, samples, seed_issues


def _issue(title: str, description: str = "", **kw: object) -> Issue:
    return Issue(
        IssueId("AR-ISS-090"),
        title,
        NodeIdentifier("N-SW-SUP"),
        description=description,
        **kw,
    )


@pytest.mark.parametrize("issue", seed_issues(), ids=lambda i: str(i.identifier))
def test_suggestions_agree_with_seed_registry(issue: Issue) -> None:
    s = IntakeSuggester()
    assert s.category(issue).category is issue.category
    assert s.priority(issue).level is issue.priority_level


def test_sample_categories_are_suggested() -> None:
    s = IntakeSuggester()
    for rec in samples():
        issue = issue_from_sample(rec)
        assert s.category(issue).category is issue.category


def test_delay_alone_is_never_p1() -> None:
    s = IntakeSuggester()
    late = _issue("Delivery delay of the portal", severity=Severity.CRITICAL)
    got = s.priority(late)
    assert got.level is Priority.P2
    assert got.source == "AR-SW-022"


def test_complete_outage_is_p1_and_partial_impact_p2() -> None:
    s = IntakeSuggester()
    assert s.priority(_issue("Complete outage of the warehouse system")).level is (
        Priority.P1
    )
    assert s.priority(_issue("قطعی کامل سامانه انبار")).level is Priority.P1
    slow = s.priority(_issue("Reports are slow for all stations"))
    assert slow.level is Priority.P2 and "slow" in slow.matched


def test_ordinary_request_is_p3_and_low_planned_work_p4() -> None:
    s = IntakeSuggester()
    assert s.priority(_issue("Add a filter to the report page")).level is Priority.P3
    low = _issue("Portal handover checklist", severity=Severity.LOW)
    assert s.priority(low).level is Priority.P4


def test_no_category_hit_means_no_suggestion() -> None:
    got = IntakeSuggester().category(_issue("Quarterly offsite lunch"))
    assert got.category is None and got.matched == ()
    assert got.to_dict()["category"] is None


def test_umbrella_delivery_delay_beats_cause_paths_in_title() -> None:
    issue = _issue("Delivery delay from RAID controller and RAM incompatibility")
    got = IntakeSuggester().category(issue)
    assert got.category is IssueCategory.DELIVERY_DELAY


def test_intake_returns_suggestions_without_changing_issue() -> None:
    svc = IssueService(
        InMemoryIssueRepository(),
        org_directory(),
        executor_suggester=MatcherExecutorSuggester(shipped_executors()),
    )
    issue = issue_from_sample(samples()[2])  # AR-ISS-043 Flutter schedule slip
    before = (issue.category, issue.priority_level, issue.subissues)
    out = svc.intake(issue, register_duplicates=True)
    assert out.suggestions is not None
    assert (issue.category, issue.priority_level, issue.subissues) == before
    assert out.suggestions.category.category is IssueCategory.SCHEDULE
    assert "MOB" in out.suggestions.subissues
    mob = [e for e in out.suggestions.executors if e.item_id.endswith("/MOB")]
    assert mob and mob[0].executor_id == "EX-AMIN-TOURANI"
    assert set(out.suggestions.to_dict()) == {
        "category",
        "priority",
        "executors",
        "subissues",
    }


def test_executor_suggestions_follow_existing_subissues() -> None:
    suggester = MatcherExecutorSuggester(shipped_executors(), per_item=1)
    issue = next(i for i in seed_issues() if str(i.identifier) == "AR-ISS-024")
    got = {e.item_id: e.executor_id for e in suggester.suggest(issue)}
    assert got["AR-ISS-024/WIN"] == "EX-ROOZBEH-MOHSENI"
    assert got["AR-ISS-024/HW"] == "EX-SAEED-AKBARI"


def test_without_executor_port_no_executors_are_suggested() -> None:
    svc = IssueService(InMemoryIssueRepository(), org_directory())
    assert svc.suggest(seed_issues()[0]).executors == ()
