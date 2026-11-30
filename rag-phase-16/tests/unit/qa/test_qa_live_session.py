"""Live QA path builds the Phase 3 RetrievalSession / RetrievalQuery / SimilarityScore."""

import pytest

from rag_core.qa.domain.model import QaRequest, QaStatus
from rag_core.rag.domain.model import (
    AnswerKind,
    RetrievalQuery,
    RetrievalSession,
    SimilarityScore,
    similarity,
)
from tests.unit.qa.test_qa_service import hybrid_service, lexical_service

pytestmark = [pytest.mark.qa]


def test_grounded_answer_closes_session_as_grounded() -> None:
    svc, _ = lexical_service(
        "Hourly leave is limited to 4 hours per day [AR-HR-005 §1/en]."
    )
    ans = svc.ask(QaRequest("What is the hourly leave limit?", "N-HR"))
    session = ans.session
    assert isinstance(session, RetrievalSession)
    assert isinstance(session.query, RetrievalQuery)
    assert str(session.query.node_scope) == "N-HR" and session.query.language.value == "en"
    assert session.hits and all(isinstance(h.score, SimilarityScore) for h in session.hits)
    assert [h.chunk_id for h in session.hits] == ans.retrieved
    assert session.answer is not None and session.answer.kind is AnswerKind.GROUNDED
    assert session.answer.citations == ans.to_rag_answer().citations
    assert [e.name for e in session.events] == ["AnswerGenerated"]
    assert "session" not in ans.to_dict()


def test_refusal_closes_session_as_abstained() -> None:
    svc, _ = lexical_service()
    ans = svc.ask(QaRequest("What is the pets policy?", "N-CEO"))
    assert ans.status is not QaStatus.ANSWERED
    assert ans.session is not None and ans.session.answer is not None
    assert ans.session.answer.kind is AnswerKind.ABSTAINED
    assert ans.session.events[-1].name == "AnswerAbstained"


def test_invalid_citation_session_is_not_grounded() -> None:
    svc, _ = lexical_service("The limit is 4 hours [AR-HR-005 §9] [AR-BRD-003 §1].")
    ans = svc.ask(QaRequest("What is the hourly leave limit?", "N-HR"))
    assert ans.session is not None and ans.session.answer is not None
    assert ans.session.answer.kind is AnswerKind.ABSTAINED
    assert ans.session.answer.text == "UNVERIFIED"


def test_session_drops_out_of_scope_evidence() -> None:
    svc, _ = hybrid_service()
    ans = svc.ask(QaRequest("What is the hourly leave limit?", "N-SUP"))
    session = ans.session
    assert session is not None
    # out-of-scope probe evidence is recorded as not allowed and dropped by the aggregate
    assert all(h.allowed for h in session.hits)
    in_scope_docs = {h.document_id for h in session.hits}
    assert "AR-HR-005" not in in_scope_docs


def test_hybrid_scores_are_cosine_clamped() -> None:
    svc, _ = hybrid_service()
    ans = svc.ask(QaRequest("Priority 1 response time?", "N-SUP"))
    assert ans.session is not None
    assert all(0.0 <= h.score.value <= 1.0 for h in ans.session.hits)


def test_similarity_mapping() -> None:
    assert similarity(None).value == 0.0
    assert similarity(-0.2).value == 0.0
    assert similarity(1.3).value == 1.0
    assert similarity(6.0, 12.0).value == 0.5
