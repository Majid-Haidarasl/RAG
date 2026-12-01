"""Anti-corruption layer: a generated RFP draft -> knowledge ``GeneratedDocument`` (spec 15.1).

The RFP keeps its own id (``AR-RFP-1403-07``) as the document id, one chunk
per RFP section, and is linked to its origin issues (the issue and sub-issue
ids the draft names).
"""

from __future__ import annotations

from rag_core.knowledge.domain.generated import GeneratedDocument, GeneratedKind
from rag_core.rfp.domain.blueprint import Blueprint
from rag_core.rfp.domain.generator import RfpDraft
from rag_core.shared_kernel.errors import InvariantError
from rag_core.shared_kernel.identifiers import IssueId


def _issue_ids(values: tuple[str, ...]) -> tuple[str, ...]:
    out: list[str] = []
    for value in values:
        try:
            out.append(str(IssueId(value)))
        except InvariantError:
            continue
    return tuple(dict.fromkeys(out))


def rfp_document(draft: RfpDraft, blueprint: Blueprint) -> GeneratedDocument:
    if draft.rfp_id != blueprint.rfp_id:
        raise InvariantError(f"draft {draft.rfp_id} is not from blueprint {blueprint.rfp_id}")
    sections = tuple(
        (name, "\n".join(lines)) for name, lines in draft.lines.items() if lines
    ) or (("text", draft.text),)
    title = blueprint.title_fa if draft.language == "fa" else blueprint.title_en
    refs = (blueprint.reference_document,) if blueprint.reference_document else ()
    return GeneratedDocument(
        document_id=draft.rfp_id,
        kind=GeneratedKind.RFP,
        language=draft.language,
        title=title,
        owning_node=blueprint.owner_node,
        sections=sections,
        origin_issues=_issue_ids(draft.items + draft.issues),
        source_refs=refs,
        metadata={
            "rfp_id": draft.rfp_id,
            "blueprint_id": draft.blueprint_id,
            "requirement_ids": list(draft.requirement_ids),
            "gap_ids": list(draft.gap_ids),
        },
    )
