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
