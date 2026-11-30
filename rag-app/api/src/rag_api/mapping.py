from __future__ import annotations

import re

from rag_core.ingestion.domain.catalog import lookup
from rag_core.judging.domain.cases import SourceBlock
from rag_core.qa.domain.citations import ParsedCitation, VerifiedCitation
from rag_core.qa.domain.model import QaAnswer, QaStatus
from rag_core.rag.domain.records import SourceRef, record_key
from rag_core.shared_kernel.errors import NotFoundError
from rag_core.shared_kernel.fact_ports import FactCheckResult
from rag_core.shared_kernel.identifiers import NodeIdentifier

from rag_api.runtime import RagRuntime
from rag_api.schemas import (
    AskResponse,
    CitationOut,
    EscalationOut,
    PromoteRequest,
    RelatedOut,
    SourceOut,
)

_CITE_DOC = re.compile(
    r"(AR-[A-Z]{2,5}-\d{2,4}(?:-\d{2,4})?)"
    r"(?:\s*§\s*(\d+))?",
    re.IGNORECASE,
)

_HEADING_SEP = " > "
_LANG_SUFFIXES = ("/fa", "/en")


def node_name_fa(runtime: RagRuntime, node_id: str) -> str | None:
    try:
        return runtime.scope.org.get(NodeIdentifier(node_id)).name_fa
    except NotFoundError:
        return None


def _strip_lang_suffix(label: str) -> str:
    for suffix in _LANG_SUFFIXES:
        if label.endswith(suffix):
            return label[: -len(suffix)]
    return label


def _heading_parts(heading_path: str) -> list[str]:
    if not heading_path:
        return []
    return heading_path.split(_HEADING_SEP)


def _fact_flag(result: FactCheckResult) -> str:
    return f"{result.claim.kind.value}:{result.claim.raw_text}"


def source_out(
    ref: SourceRef,
    runtime: RagRuntime,
    cited_labels: set[str],
) -> SourceOut:
    key = record_key(ref.document_id, ref.version, ref.language, ref.order)
    try:
        excerpt = runtime.retriever.store.get(key).text[:500]
    except NotFoundError:
        excerpt = ""
    entry = lookup(ref.document_id)
    title_fa = entry.title_fa if entry is not None else ref.document_id
    title_en = entry.title_en if entry is not None else ref.document_id
    return SourceOut(
        label=ref.label,
        key=key,
        document_id=ref.document_id,
        title_fa=title_fa,
        title_en=title_en,
        version=ref.version,
        language=ref.language,
        order=ref.order,
        heading_path=_heading_parts(ref.heading_path),
        page=ref.page,
        paragraph=ref.paragraph,
        excerpt=excerpt,
        cited=ref.label in cited_labels,
    )


def _parse_citation_label(label: str) -> ParsedCitation:
    raw = label.strip()
    bracketed = raw if raw.startswith("[") else f"[{raw}]"
    match = _CITE_DOC.search(raw)
    if match is None:
        return ParsedCitation(bracketed, "AR-UNK-000")
    doc = match.group(1).upper()
    order = int(match.group(2)) if match.group(2) else None
    return ParsedCitation(bracketed, doc, order)


def from_promote_request(body: PromoteRequest) -> tuple[QaAnswer, tuple[SourceBlock, ...]]:
    citations = [
        VerifiedCitation(
            _parse_citation_label(item.label),
            item.valid,
            item.granularity or ("document" if item.valid else "none"),
        )
        for item in body.citations
    ]
    used_chunks = [
        SourceRef(
            document_id=src.document_id,
            version=src.version,
            language=src.language,
            order=src.order,
            heading_path=" > ".join(src.heading_path),
            page=src.page,
            paragraph=src.paragraph,
        )
        for src in body.sources
    ]
    blocks = tuple(
        SourceBlock(
            label=src.label,
            text=src.excerpt,
            document_id=src.document_id,
            order=src.order,
            language=src.language,
        )
        for src in body.sources
    )
    answer = QaAnswer(
        question=body.question,
        node=body.node_id,
        language=body.language,
        status=QaStatus(body.status),
        text=body.text,
        citations=citations,
        used_chunks=used_chunks,
    )
    return answer, blocks


def to_ask_response(answer: QaAnswer, runtime: RagRuntime) -> AskResponse:
    cited_labels = {
        _strip_lang_suffix(label)
        for citation in answer.citations
        if citation.valid
        for label in citation.block_labels
    }
    sources = [source_out(ref, runtime, cited_labels) for ref in answer.used_chunks]
    sources.sort(key=lambda item: 0 if item.cited else 1)

    escalation: EscalationOut | None = None
    if answer.escalation is not None and answer.escalation.action == "escalate":
        escalation = EscalationOut(
            target=answer.escalation.target,
            target_name_fa=node_name_fa(runtime, answer.escalation.target),
            reason=answer.escalation.reason,
        )

    return AskResponse(
        status=answer.status.value,  # type: ignore[arg-type]
        grounded=answer.grounded,
        text=answer.text,
        language=answer.language,
        node_id=answer.node,
        node_name_fa=node_name_fa(runtime, answer.node),
        citations=[
            CitationOut(
                label=citation.citation.label,
                valid=citation.valid,
                granularity=citation.granularity or None,
                reason=citation.reason or None,
            )
            for citation in answer.citations
        ],
        sources=sources,
        related=RelatedOut(
            documents=list(answer.related.documents),
            issues=list(answer.related.issues),
            executors=list(answer.related.executors),
        ),
        escalation=escalation,
        fact_flags=[_fact_flag(item) for item in answer.fact_check.unsupported],
        model=answer.model or None,
        prompt_version=answer.prompt_version or None,
        timings_s={key: round(value, 3) for key, value in answer.timings_s.items()},
    )
