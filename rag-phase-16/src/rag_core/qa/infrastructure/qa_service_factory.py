"""Build ``NodeScopedQaService`` for API and scripts (no Ollama imports)."""

from __future__ import annotations

from rag_core.ike.domain.model import IkeGraph
from rag_core.qa.application.service import NodeScopedQaService, QaConfig
from rag_core.qa.domain.ports import ChatModelPort
from rag_core.qa.domain.prompts import QaPromptSet
from rag_core.rag.domain.context import ContextAssembler
from rag_core.rag.domain.retriever import HybridRetriever


def make_qa_service(
    retriever: HybridRetriever,
    assembler: ContextAssembler,
    chat: ChatModelPort,
    prompts: QaPromptSet,
    *,
    config: QaConfig,
    model_name: str,
    ike_graph: IkeGraph | None = None,
) -> NodeScopedQaService:
    """Shared constructor so callers can pass an optional ``ike_graph`` uniformly."""
    return NodeScopedQaService(
        retriever,
        assembler,
        chat,
        prompts,
        config=config,
        model_name=model_name,
        ike_graph=ike_graph,
    )
