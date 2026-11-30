"""FeedbackReport summary built from FeedbackDraft + evaluation."""

import pytest

from rag_core.proposals.application.services import ProposalService
from rag_core.proposals.domain.feedback import feedback_report
from rag_core.qa.domain.fact_check import CitedFactValidator, source_numbers
from tests.fixtures.rfp.samples import (
    DOCS,
    registry_texts,
    shipped_blueprint,
    shipped_registry,
)

pytestmark = pytest.mark.proposals


def test_feedback_report_from_draft() -> None:
    reg = shipped_registry()
    service = ProposalService(
        [shipped_blueprint()],
        DOCS,
        registry_texts(reg),
        CitedFactValidator(),
        source_numbers,
    )
    audit = service.audit(reg)
    assert audit.evaluation is not None
    drafts = service.feedback(reg, audit.evaluation)
    reports = service.feedback_reports(reg, audit.evaluation)
    assert drafts and reports
    pid = next(iter(drafts))
    draft = drafts[pid]["en"]
    report = feedback_report(draft, audit.evaluation)
    assert report.proposal_id == draft.proposal_id
    assert report.rfp_id == draft.rfp_id
    assert reports[pid]["en"].recommendation == report.recommendation
    assert report.to_dict()["gaps"] == list(draft.gaps)


def _reports():
    reg = shipped_registry()
    service = ProposalService(
        [shipped_blueprint()],
        DOCS,
        registry_texts(reg),
        CitedFactValidator(),
        source_numbers,
    )
    audit = service.audit(reg)
    assert audit.evaluation is not None
    return service.feedback_reports(reg, audit.evaluation)


def test_feedback_report_strengths_and_weaknesses_from_criteria() -> None:
    reports = _reports()
    a, b = reports["PRP-A"]["en"], reports["PRP-B"]["en"]
    assert a.strengths == ("CRT-TECH (Technical) 82",)
    assert a.weaknesses == ("CRT-FIN (Financial) 74",)
    assert b.strengths == ("CRT-FIN (Financial) 86",)
    assert b.weaknesses[0] == "CRT-TECH (Technical) 68"
    # recorded evaluator feedback is kept as a weakness
    assert "test plan" in b.weaknesses[1]


def test_feedback_report_assumptions_and_ambiguities_from_clarifications() -> None:
    reports = _reports()
    a_en, a_fa = reports["PRP-A"]["en"], reports["PRP-A"]["fa"]
    assert a_en.unclear_assumptions == ("assumptions behind the seven weeks",)
    assert a_en.ambiguities == ("reproducible builds", "source handover")
    # Persian follows the English marker by position
    assert len(a_fa.unclear_assumptions) == 1 and len(a_fa.ambiguities) == 2
    b = reports["PRP-B"]["en"]
    assert b.unclear_assumptions == ()
    assert len(b.ambiguities) == 3


def test_feedback_report_technical_risks_empty_when_compliant() -> None:
    reports = _reports()
    assert reports["PRP-A"]["en"].technical_risks == ()
    data = reports["PRP-A"]["fa"].to_dict()
    for key in (
        "strengths",
        "weaknesses",
        "unclear_assumptions",
        "technical_risks",
        "ambiguities",
    ):
        assert isinstance(data[key], list)


def test_feedback_report_without_context_keeps_empty_lists() -> None:
    reg = shipped_registry()
    service = ProposalService(
        [shipped_blueprint()],
        DOCS,
        registry_texts(reg),
        CitedFactValidator(),
        source_numbers,
    )
    audit = service.audit(reg)
    assert audit.evaluation is not None
    draft = service.feedback(reg, audit.evaluation)["PRP-B"]["en"]
    report = feedback_report(draft, audit.evaluation)
    # criterion extremes need only the evaluation; registry-based fields stay empty
    assert report.strengths == ("CRT-FIN 86",)
    assert report.unclear_assumptions == () and report.ambiguities == ()
