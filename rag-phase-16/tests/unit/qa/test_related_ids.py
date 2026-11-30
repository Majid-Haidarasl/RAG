"""QaAnswer.related: documents from retrieval; issues/executors from IKE; dual JSON shape."""

from __future__ import annotations

from rag_core.ike.domain.model import (
    IkeGraph,
    IkeRelation,
    RelationConfidence,
    RelationType,
)
from rag_core.qa.application.service import (
    RELATED_MAX,
    build_related_refs,
    related_document_ids,
)
from rag_core.qa.domain.model import RelatedRefs
from rag_core.rag.domain.records import ChunkRecord, SearchFilters
from rag_core.rag.domain.retriever import Hit, RetrievalResult
from rag_core.research_gaps.infrastructure.quality_sources import (
    _answer_rows_from_phase8,
)
from rag_core.shared_kernel.identifiers import NodeIdentifier


def _rel(src: str, dst: str, kind: RelationType) -> IkeRelation:
    return IkeRelation(src, dst, kind, RelationConfidence(1.0))


def _hit(doc: str, order: int = 1, rank: int = 1) -> Hit:
    record = ChunkRecord(
        key=f"{doc}#c{order:04d}",
        document_id=doc,
        language="en",
        version="1.0",
        order=order,
        text=f"chunk of {doc}",
        owner_node="N-LIB",
    )
    return Hit(
        record=record,
        rank=rank,
        fused_score=1.0 / rank,
        vector_score=0.9,
        lexical_score=5.0,
    )


def test_related_document_ids_unique_rank_order_capped() -> None:
    hits = [
        _hit("AR-HW-012", 1, rank=1),
        _hit("AR-HW-015", 1, rank=2),
        _hit("AR-HW-012", 2, rank=3),  # duplicate doc → skipped
        _hit("AR-SW-019", 1, rank=4),
    ]
    for i in range(1, 15):
        hits.append(_hit(f"AR-DOC-{i:03d}", 1, rank=4 + i))
    result = RetrievalResult(
        query="q", node="N-LIB", filters=SearchFilters(), hits=hits
    )
    related = related_document_ids(result)
    assert related[0:3] == ["AR-HW-012", "AR-HW-015", "AR-SW-019"]
    assert len(related) == RELATED_MAX
    assert len(set(related)) == RELATED_MAX


def test_build_related_refs_from_fake_ike_graph() -> None:
    graph = IkeGraph(NodeIdentifier("N-LIB"))
    graph.add_checked(_rel("AR-ISS-024/HW", "AR-HW-012", RelationType.RELATES_TO))
    graph.add_checked(_rel("AR-ISS-024/HW", "AR-ISS-031", RelationType.SIMILAR_ISSUE))
    graph.add_checked(_rel("EX-SAEED-AKBARI", "AR-ISS-024/HW", RelationType.CAN_HANDLE))
    graph.add_checked(
        _rel("EX-FARZANEH-JAVADI", "AR-ISS-024/HW", RelationType.EXECUTOR_WORKED_ON)
    )
    result = RetrievalResult(
        query="q",
        node="N-LIB",
        filters=SearchFilters(),
        hits=[_hit("AR-HW-012")],
    )
    related = build_related_refs(result, graph)
    assert related.documents == ["AR-HW-012"]
    assert "AR-ISS-024/HW" in related.issues
    assert "AR-ISS-031" in related.issues
    assert "EX-SAEED-AKBARI" in related.executors
    assert "EX-FARZANEH-JAVADI" in related.executors


def test_related_refs_from_legacy_list_json() -> None:
    legacy = ["AR-HW-012", "AR-SW-019"]
    parsed = RelatedRefs.from_raw(legacy)
    assert parsed.documents == legacy
    assert parsed.issues == []
    assert parsed.executors == []


def test_phase8_loader_accepts_legacy_related_list() -> None:
    payload = {
        "live": {
            "answers": [
                {
                    "id": "a1",
                    "question": "q",
                    "node": "N-CEO",
                    "confidence": 0.7,
                    "related": ["AR-HW-012", "AR-HR-005"],
                }
            ]
        }
    }
    rows = _answer_rows_from_phase8(payload)
    assert rows[0]["related"] == {
        "documents": ["AR-HW-012", "AR-HR-005"],
        "issues": [],
        "executors": [],
    }
