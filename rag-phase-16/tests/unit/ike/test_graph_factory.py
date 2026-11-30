"""IKE graph soft-fail factory (fakes only; no live Ollama)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from rag_core.ike.domain.model import (
    IkeGraph,
    IkeRelation,
    RelationConfidence,
    RelationType,
)
from rag_core.ike.infrastructure.graph_factory import (
    resolve_ike_graph,
    write_ike_graph,
)
from rag_core.rag.infrastructure.config import (
    IkeSettings,
    QaSettings,
    RagSettings,
    RelatedRefsSettings,
)
from rag_core.shared_kernel.identifiers import NodeIdentifier

pytestmark = pytest.mark.ike


def _settings(*, use_ike: bool, graph_path: str) -> RagSettings:
    return RagSettings(
        qa=QaSettings(related_refs=RelatedRefsSettings(use_ike=use_ike)),
        ike=IkeSettings(graph_path=graph_path),
    )


def _sample_graph() -> IkeGraph:
    graph = IkeGraph(NodeIdentifier("N-LIB"))
    graph.add_checked(
        IkeRelation(
            "AR-ISS-024/HW",
            "AR-HW-012",
            RelationType.RELATES_TO,
            RelationConfidence(0.9),
            "note-a",
        )
    )
    graph.add_checked(
        IkeRelation(
            "EX-SAEED-AKBARI",
            "AR-ISS-024/HW",
            RelationType.CAN_HANDLE,
            RelationConfidence(1.0),
        )
    )
    return graph


def test_resolve_ike_graph_returns_graph_when_file_valid(tmp_path: Path) -> None:
    path = tmp_path / "ike-graph.json"
    write_ike_graph(_sample_graph(), path)
    graph = resolve_ike_graph(
        _settings(use_ike=True, graph_path=path.name), tmp_path
    )
    assert graph is not None
    assert len(graph.relations) == 2
    assert graph.of_type(RelationType.RELATES_TO)


def test_resolve_ike_graph_disabled_returns_none(tmp_path: Path) -> None:
    path = tmp_path / "ike-graph.json"
    write_ike_graph(_sample_graph(), path)
    graph = resolve_ike_graph(
        _settings(use_ike=False, graph_path=path.name), tmp_path
    )
    assert graph is None


def test_resolve_ike_graph_missing_file_warns_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        graph = resolve_ike_graph(
            _settings(use_ike=True, graph_path="missing.json"), tmp_path
        )
    assert graph is None
    matches = [r for r in caplog.records if "documents-only related refs" in r.getMessage()]
    assert len(matches) == 1


def test_resolve_ike_graph_invalid_file_warns_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{not-json", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        graph = resolve_ike_graph(
            _settings(use_ike=True, graph_path=path.name), tmp_path
        )
    assert graph is None
    matches = [r for r in caplog.records if "documents-only related refs" in r.getMessage()]
    assert len(matches) == 1


def test_ike_graph_to_dict_from_dict_round_trip_all_relation_types() -> None:
    """Every RelationType survives to_dict → from_dict with confidence and note."""
    graph = IkeGraph(NodeIdentifier("N-SW"))
    samples: list[tuple[str, str, RelationType, float, str]] = [
        ("AR-ISS-024", "AR-HW-012", RelationType.RELATES_TO, 0.91, "relates"),
        ("EX-SAEED-AKBARI", "AR-ISS-024", RelationType.CAN_HANDLE, 0.82, "handle"),
        ("AR-HW-012", "AR-ISS-024", RelationType.EVIDENCE_FOR, 0.73, "evidence"),
        ("AR-ISS-024", "missing-topic", RelationType.KNOWLEDGE_LACK, 0.64, "lack"),
        ("AR-ISS-024/HW", "AR-ISS-024/WIN", RelationType.DEPENDS_ON, 0.55, "dep"),
        ("AR-ISS-024/HW", "AR-ISS-024", RelationType.PART_OF, 1.0, "part"),
        ("AR-ISS-024", "AR-ISS-031", RelationType.SIMILAR_ISSUE, 0.46, "similar"),
        ("AR-ISS-024", "AR-ISS-031", RelationType.BLOCKED_BY, 0.37, "blocked"),
        (
            "EX-FARZANEH-JAVADI",
            "AR-ISS-024",
            RelationType.EXECUTOR_WORKED_ON,
            0.28,
            "worked",
        ),
        ("AR-SW-019", "AR-ISS-024", RelationType.SUPPORTS, 0.19, "supports"),
        ("AR-HW-012", "AR-SW-019", RelationType.CONFLICTS, 0.11, "conflict"),
    ]
    assert {kind for _, _, kind, _, _ in samples} == set(RelationType)
    for src, dst, kind, conf, note in samples:
        graph.add_checked(
            IkeRelation(src, dst, kind, RelationConfidence(conf), note)
        )
    restored = IkeGraph.from_dict(graph.to_dict())
    assert str(restored.node_id) == str(graph.node_id)
    assert len(restored.relations) == len(RelationType) == 11
    original = {(r.source_id, r.target_id, r.relation_type, r.source_note): r for r in graph.relations}
    for rel in restored.relations:
        key = (rel.source_id, rel.target_id, rel.relation_type, rel.source_note)
        assert key in original
        assert rel.confidence.value == round(original[key].confidence.value, 4)
        assert rel.to_dict() == original[key].to_dict()


def test_write_ike_graph_is_atomic_json(tmp_path: Path) -> None:
    path = tmp_path / "out" / "ike-graph.json"
    write_ike_graph(_sample_graph(), path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["node"] == "N-LIB"
    assert len(data["relations"]) == 2
