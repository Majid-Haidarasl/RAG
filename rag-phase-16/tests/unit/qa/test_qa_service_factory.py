"""make_qa_service passes ike_graph (no Ollama imports)."""

from __future__ import annotations

from pathlib import Path

import pytest

from rag_core.ike.domain.model import IkeGraph
from rag_core.qa.application.service import QaConfig
from rag_core.qa.infrastructure.prompt_yaml import load_qa_prompts
from rag_core.qa.infrastructure.qa_service_factory import make_qa_service
from rag_core.rag.application.indexing import build_retriever
from rag_core.rag.domain.context import ContextAssembler
from rag_core.shared_kernel.identifiers import NodeIdentifier
from tests.fixtures.rag.fakes import FakeChat, sample_records

pytestmark = pytest.mark.qa

PROMPTS = load_qa_prompts(
    Path(__file__).resolve().parents[3] / "config" / "prompts" / "qa"
)


def test_make_qa_service_passes_ike_graph() -> None:
    graph = IkeGraph(NodeIdentifier("N-LIB"))
    service = make_qa_service(
        build_retriever(sample_records()),
        ContextAssembler(),
        FakeChat("INSUFFICIENT_CONTEXT"),
        PROMPTS,
        config=QaConfig(evidence_min_lexical=2.0),
        model_name="fake",
        ike_graph=graph,
    )
    assert service.ike_graph is graph


def test_make_qa_service_default_ike_graph_none() -> None:
    service = make_qa_service(
        build_retriever(sample_records()),
        ContextAssembler(),
        FakeChat("INSUFFICIENT_CONTEXT"),
        PROMPTS,
        config=QaConfig(evidence_min_lexical=2.0),
        model_name="fake",
    )
    assert service.ike_graph is None
