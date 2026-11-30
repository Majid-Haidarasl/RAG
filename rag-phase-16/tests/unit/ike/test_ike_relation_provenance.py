"""IkeRelation created_at / provenance (spec 13): optional, stamped by the builder."""

import pytest

from rag_core.ike.application.services import IkeService
from rag_core.ike.domain.builder import (
    PROV_LACKS,
    PROV_REFERRALS,
    PROV_REGISTRY,
    IkeGraphBuilder,
)
from rag_core.ike.domain.model import (
    IkeGraph,
    IkeRelation,
    RelationConfidence,
    RelationType,
)
from tests.fixtures.ike.samples import sample_issue, sample_referrals

pytestmark = [pytest.mark.ike, pytest.mark.ike_model]

STAMP = "2026-01-02T03:04:05+00:00"


def test_old_relation_json_without_fields_still_loads() -> None:
    old = {
        "source": "AR-ISS-050/HW",
        "target": "AR-ISS-050",
        "type": "part_of",
        "confidence": 1.0,
        "note": "sub-issue of",
    }
    rel = IkeRelation.from_dict(old)
    assert rel.created_at == "" and rel.provenance == ""
    graph = IkeGraph.from_dict({"node": "N-LIB", "relations": [old]})
    assert graph.validate() == []


def test_relation_round_trip_keeps_fields() -> None:
    rel = IkeRelation(
        "AR-ISS-050/HW",
        "AR-ISS-050",
        RelationType.PART_OF,
        RelationConfidence(1.0),
        "sub-issue of",
        created_at=STAMP,
        provenance=PROV_REGISTRY,
    )
    data = rel.to_dict()
    assert data["created_at"] == STAMP and data["provenance"] == PROV_REGISTRY
    assert IkeRelation.from_dict(data) == rel


def test_builder_without_clock_stamps_provenance_only() -> None:
    graph = IkeGraphBuilder().build(sample_issue(), sample_referrals())
    assert graph.relations
    assert all(r.provenance for r in graph.relations)
    assert all(r.created_at == "" for r in graph.relations)
    assert {r.provenance for r in graph.of_type(RelationType.PART_OF)} == {
        PROV_REGISTRY
    }
    assert {r.provenance for r in graph.of_type(RelationType.CAN_HANDLE)} == {
        PROV_REFERRALS
    }
    assert {r.provenance for r in graph.of_type(RelationType.KNOWLEDGE_LACK)} == {
        PROV_LACKS
    }


def test_service_clock_sets_created_at_and_graph_reloads() -> None:
    graph = IkeService(clock=lambda: STAMP).build(sample_issue(), sample_referrals())
    assert {r.created_at for r in graph.relations} == {STAMP}
    again = IkeGraph.from_dict(graph.to_dict())
    assert [r.to_dict() for r in again.relations] == [
        r.to_dict() for r in graph.relations
    ]


def test_stamping_does_not_change_relation_counts() -> None:
    plain = IkeGraphBuilder().build(sample_issue(), sample_referrals())
    timed = IkeGraphBuilder(lambda: STAMP).build(sample_issue(), sample_referrals())
    assert plain.counts() == timed.counts()
    assert [r.key for r in plain.relations] == [r.key for r in timed.relations]
