"""Spec 7.1 / 15.1: generated RFPs, evaluation reports and feedback as knowledge items."""

import pytest

from rag_core.knowledge.application.generated import GeneratedKnowledgeRecorder
from rag_core.knowledge.domain.generated import (
    GeneratedDocument,
    GeneratedKind,
    derived_document_id,
)
from rag_core.knowledge.domain.model import ChunkStatus, VersionStatus
from rag_core.knowledge.infrastructure.memory import InMemoryKnowledgeItemRepository
from rag_core.proposals.domain.evaluation import evaluate
from rag_core.proposals.domain.feedback import build_feedback, feedback_report
from rag_core.proposals.infrastructure.knowledge_acl import (
    evaluation_document,
    evaluation_document_id,
    feedback_document,
)
from rag_core.rfp.domain.generator import build_rfp, select_candidates
from rag_core.rfp.infrastructure.knowledge_acl import rfp_document
from rag_core.shared_kernel.errors import InvariantError
from rag_core.shared_kernel.identifiers import DocumentId
from rag_core.shared_kernel.language import LanguageCode
from tests.fixtures.rfp.samples import (
    CYCLE,
    TARGETS,
    gap_views,
    item_view,
    key_views,
    shipped_blueprint,
    shipped_registry,
)

pytestmark = pytest.mark.knowledge


def _draft(language: str):
    bp = shipped_blueprint()
    key = {k.issue_id: k for k in key_views()}
    candidates = select_candidates(key_views(), [bp], ("procurement",), TARGETS)
    return build_rfp(bp, candidates, key, gap_views(), language, CYCLE, item_view())


def test_rfp_is_recorded_as_knowledge_linked_to_origin_issues() -> None:
    repo = InMemoryKnowledgeItemRepository()
    recorder = GeneratedKnowledgeRecorder(repo)
    bp = shipped_blueprint()
    out = recorder.record(rfp_document(_draft("en"), bp))
    assert (out.document_id, out.kind, out.action, out.version) == (
        "AR-RFP-1403-07", "rfp", "registered", "1.0",
    )
    assert "AR-ISS-024/WEB" in out.origin_issues and "AR-ISS-035" in out.origin_issues
    item = repo.find_by_document(DocumentId("AR-RFP-1403-07"))
    assert item is not None and item.scope.subject_domain == "rfp"
    assert str(item.owning_node) == bp.owner_node
    version = item.active_version(LanguageCode.EN)
    assert version.metadata["knowledge_type"] == "rfp"
    assert version.metadata["origin_issues"] == list(out.origin_issues)
    assert version.metadata["source_refs"] == ["AR-RFP-025"]
    assert version.metadata["blueprint_id"] == bp.blueprint_id
    sections = [c.section for c in version.chunks]
    assert sections[0] == "identity" and "criteria" in sections
    assert all(c.chunk_id.startswith("AR-RFP-1403-07#c") for c in version.chunks)
    fa = recorder.record(rfp_document(_draft("fa"), bp))
    assert fa.action == "added_language" and fa.language == "fa"


def test_recording_the_same_text_is_a_no_op_and_a_change_is_a_new_version() -> None:
    repo = InMemoryKnowledgeItemRepository()
    recorder = GeneratedKnowledgeRecorder(repo)
    doc = rfp_document(_draft("en"), shipped_blueprint())
    recorder.record(doc)
    assert recorder.record(doc).action == "unchanged"
    changed = GeneratedDocument(
        **{**doc.__dict__, "sections": doc.sections + (("note", "Clarified scope."),)}
    )
    out = recorder.record(changed)
    assert (out.action, out.version) == ("new_version", "1.1")
    item = repo.find_by_document(DocumentId(doc.document_id))
    assert item is not None
    old = item.get_version(item.versions[0].tag, LanguageCode.EN)
    assert old.status is VersionStatus.SUPERSEDED
    assert all(c.status is ChunkStatus.RETIRED for c in old.chunks)
    assert item.active_version(LanguageCode.EN).metadata["knowledge_type"] == "rfp"


def test_evaluation_report_and_feedback_are_recorded() -> None:
    bp, reg = shipped_blueprint(), shipped_registry()
    evaluation = evaluate(bp, reg)
    repo = InMemoryKnowledgeItemRepository()
    recorder = GeneratedKnowledgeRecorder(repo)
    ev = recorder.record(evaluation_document(evaluation, bp, "en"))
    assert (ev.document_id, ev.kind) == ("AR-EVL-1403-07", "proposal_evaluation")
    item = repo.find_by_document(DocumentId("AR-EVL-1403-07"))
    assert item is not None
    chunks = {c.section: c.text for c in item.active_version(LanguageCode.EN).chunks}
    assert "weighted score: 78.8" in chunks["prp_a"]
    assert chunks["decision"].startswith("selected: PRP-A")
    draft = build_feedback(bp, reg, evaluation, "PRP-B", "en")
    report = feedback_report(draft, evaluation, bp, reg)
    fb = recorder.record(feedback_document(draft, bp, report))
    assert fb.kind == "feedback"
    assert fb.document_id == derived_document_id("FBK", "AR-RFP-1403-07", "PRP-B")
    fb_item = repo.find_by_document(DocumentId(fb.document_id))
    assert fb_item is not None and fb_item.scope.subject_domain == "feedback"
    meta = fb_item.active_version(LanguageCode.EN).metadata
    assert meta["proposal_id"] == "PRP-B" and meta["rfp_id"] == "AR-RFP-1403-07"
    assert meta["source_refs"] == ["AR-RFP-1403-07", "AR-EVL-1403-07"]
    sections = [c.section for c in fb_item.active_version(LanguageCode.EN).chunks]
    assert sections[0] == "feedback" and "recommendation" in sections
    fa = recorder.record(evaluation_document(evaluation, bp, "fa"))
    assert fa.action == "added_language"
    assert {i.scope.subject_domain for i in repo.all()} == {"proposal_evaluation", "feedback"}


def test_generated_document_invariants() -> None:
    base = {
        "document_id": "AR-RFP-1403-07",
        "kind": GeneratedKind.RFP,
        "language": "en",
        "title": "t",
        "owning_node": "N-SW",
        "sections": (("a", "text"),),
    }
    GeneratedDocument(**base)
    with pytest.raises(InvariantError):
        GeneratedDocument(**{**base, "sections": (("a", "  "),)})
    with pytest.raises(InvariantError):
        GeneratedDocument(**{**base, "document_id": "RFP-7"})
    with pytest.raises(InvariantError):
        GeneratedDocument(**{**base, "origin_issues": ("ISS-1",)})
    with pytest.raises(InvariantError):
        GeneratedDocument(**{**base, "title": " "})
    assert evaluation_document_id("AR-RFP-1403-07") == "AR-EVL-1403-07"
    assert derived_document_id("FBK", "x", "y") == derived_document_id("FBK", "x", "y")
