"""_make_service and /ask pass IKE-backed related issues/executors (fakes only)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from rag_core.ike.domain.model import (
    IkeGraph,
    IkeRelation,
    RelationConfidence,
    RelationType,
)
from rag_core.qa.application.service import QaConfig
from rag_core.qa.domain.model import RELATED_MAX
from rag_core.qa.domain.prompts import QaPromptSet
from rag_core.rag.application.indexing import build_retriever
from rag_core.rag.domain.context import ContextAssembler
from rag_core.rag.domain.records import ChunkRecord
from rag_core.shared_kernel.identifiers import NodeIdentifier

from rag_api.fake_models import FakeChatModel
from rag_api.main import create_app
from rag_api.runtime import _make_service, build_runtime
from rag_api.settings import ApiSettings


def _rel(src: str, dst: str, kind: RelationType) -> IkeRelation:
    return IkeRelation(src, dst, kind, RelationConfidence(1.0))


def test_make_service_passes_ike_graph() -> None:
    record = ChunkRecord(
        key="AR-HR-005#c0001",
        document_id="AR-HR-005",
        language="fa",
        version="1.0",
        order=1,
        text="مرخصی",
        owner_node="N-ADM-HR",
    )
    graph = IkeGraph(NodeIdentifier("N-ADM-HR"))
    prompts = QaPromptSet(
        prompt_id="t",
        version="1",
        system="answer in ${answer_language}; refuse with ${refusal_token}",
        user="Q: ${question}\nC:\n${context}",
        messages={
            "not_found": {"fa": "n", "en": "n"},
            "insufficient": {"fa": "i", "en": "i"},
            "out_of_scope": {"fa": "o", "en": "o"},
        },
    )
    service = _make_service(
        build_retriever([record]),
        ContextAssembler(),
        FakeChatModel(),
        prompts,
        QaConfig(evidence_min_lexical=1.0),
        "fake",
        ike_graph=graph,
    )
    assert service.ike_graph is graph


def test_ask_related_issues_and_executors_from_fake_graph(monkeypatch) -> None:
    graph = IkeGraph(NodeIdentifier("N-ADM-HR"))
    graph.add_checked(_rel("AR-ISS-024/HW", "AR-HR-005", RelationType.RELATES_TO))
    graph.add_checked(
        _rel("AR-ISS-024/HW", "AR-ISS-031", RelationType.SIMILAR_ISSUE)
    )
    graph.add_checked(
        _rel("EX-SAEED-AKBARI", "AR-ISS-024/HW", RelationType.CAN_HANDLE)
    )
    graph.add_checked(
        _rel(
            "EX-FARZANEH-JAVADI",
            "AR-ISS-024/HW",
            RelationType.EXECUTOR_WORKED_ON,
        )
    )

    monkeypatch.setattr(
        "rag_api.runtime.resolve_ike_graph",
        lambda _settings, _root: graph,
    )
    settings = ApiSettings(model_mode="fake")

    def builder(api_settings: ApiSettings):
        return build_runtime(api_settings)

    with TestClient(
        create_app(settings, builder=builder, background=False)
    ) as client:
        response = client.post(
            "/api/ask",
            json={
                "question": "سقف مرخصی ساعتی در روز و در ماه چقدر است؟",
                "node_id": "N-ADM-HR",
            },
        )
    assert response.status_code == 200, response.json()
    body = response.json()
    related = body["related"]
    assert "AR-HR-005" in related["documents"]
    assert "AR-ISS-024/HW" in related["issues"]
    assert "AR-ISS-031" in related["issues"]
    assert "EX-SAEED-AKBARI" in related["executors"]
    assert "EX-FARZANEH-JAVADI" in related["executors"]
    assert len(related["documents"]) <= RELATED_MAX
    assert len(related["issues"]) <= RELATED_MAX
    assert len(related["executors"]) <= RELATED_MAX
