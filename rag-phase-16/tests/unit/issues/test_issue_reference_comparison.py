"""Spec 12.4: compare an issue with prior answers, projects and challenges."""

from __future__ import annotations

from pathlib import Path

import pytest

from rag_core.issues.application.services import IssueService
from rag_core.issues.domain.comparison import (
    IssueComparator,
    IssueProfile,
    MatchLabel,
)
from rag_core.issues.infrastructure.memory import InMemoryIssueRepository
from rag_core.issues.infrastructure.references_acl import (
    answer_profiles,
    challenge_profiles,
    project_profiles,
    reference_profiles,
)
from rag_core.knowledge.infrastructure.memory import InMemoryKnowledgeItemRepository
from rag_core.projects.infrastructure.registry_json import JsonProjectRegistry
from rag_core.qa.application.promote import PromoteAnswer, PromoteConfig
from rag_core.qa.domain.citations import ParsedCitation, VerifiedCitation
from rag_core.qa.domain.model import QaAnswer, QaStatus
from rag_core.shared_kernel.errors import InvariantError
from tests.fixtures.issues.seed import org_directory, seed_issues

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def registry():
    return JsonProjectRegistry(ROOT / "data" / "projects").load()


def _issue(key: str):
    return next(i for i in seed_issues() if str(i.identifier) == key)


def test_projects_and_challenges_become_reference_profiles(registry) -> None:
    projects = project_profiles(registry)
    challenges = challenge_profiles(registry)
    assert {p.kind for p in projects} == {"project"}
    assert {p.kind for p in challenges} == {"challenge"}
    assert len(projects) == len(registry.projects)
    azp = next(p for p in projects if p.key == "PRJ-AZP-118")
    assert azp.nodes and azp.texts
    assert any(c.key.startswith("UNS-") for c in challenges)
    assert any(c.key.startswith("CHL-") for c in challenges)


def test_of_reference_rejects_issue_kinds() -> None:
    with pytest.raises(InvariantError):
        IssueProfile.of_reference("X", "issue", ("t",))


def test_compare_references_finds_related_project_and_challenge(registry) -> None:
    refs = reference_profiles(registry)
    result = IssueComparator().compare_references(_issue("AR-ISS-031"), refs)
    assert result.label is MatchLabel.RELATED
    keys = [c.key for c in result.candidates]
    assert "UNS-DSP-SCHEDULE" in keys[:3]
    assert "PRJ-DSP-VISITOR" in keys[:3]
    assert all(c.label is not MatchLabel.DUPLICATE for c in result.candidates)
    scores = [c.score for c in result.candidates]
    assert scores == sorted(scores, reverse=True)


def test_compare_references_never_marks_duplicate() -> None:
    issue = _issue("AR-ISS-024")
    clone = IssueProfile.of_issue(issue)
    ref = IssueProfile.of_reference(
        "PRJ-CLONE",
        "project",
        clone.texts,
        nodes=clone.nodes,
        documents=clone.documents,
        contract=clone.contract,
    )
    result = IssueComparator().compare_references(issue, [ref])
    assert result.best is not None and result.best.key == "PRJ-CLONE"
    assert result.label is MatchLabel.RELATED


def test_compare_references_ignores_issue_profiles_and_empty_pool() -> None:
    issues = seed_issues()
    result = IssueComparator().compare_references(
        issues[0], [IssueProfile.of_issue(i) for i in issues[1:]]
    )
    assert result.label is MatchLabel.NEW and result.candidates == ()


def test_promoted_answers_are_compared() -> None:
    repo = InMemoryKnowledgeItemRepository()
    answer = QaAnswer(
        question="Why is the Azarpad project delayed?",
        node="N-CEO",
        language="en",
        status=QaStatus.ANSWERED,
        text="The Azarpad project is delayed by contractor payments [AR-HW-012].",
        citations=[
            VerifiedCitation(
                ParsedCitation("[AR-HW-012]", "AR-HW-012"), True, "document"
            )
        ],
        related=["AR-HW-012"],
    )
    rubric_cfg = PromoteConfig(min_judge_total=18, out_of=20)
    PromoteAnswer(repo, config=rubric_cfg).promote(answer, judge_total=19)
    profiles = answer_profiles(repo.all())
    assert len(profiles) == 1
    p = profiles[0]
    assert p.kind == "answer" and p.key.startswith("AR-ANS-")
    assert "AR-HW-012" in p.documents
    assert "N-CEO" in p.nodes


def test_intake_reports_references(registry) -> None:
    repo = InMemoryIssueRepository()
    svc = IssueService(
        repo, org_directory(), references=reference_profiles(registry)
    )
    out = svc.intake(_issue("AR-ISS-031"))
    assert out.registered
    assert out.references is not None
    assert out.references.label is MatchLabel.RELATED
    plain = IssueService(InMemoryIssueRepository(), org_directory())
    assert plain.intake(_issue("AR-ISS-031")).references is None
