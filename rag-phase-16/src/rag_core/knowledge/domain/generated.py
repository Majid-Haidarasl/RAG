"""Generated documents kept as knowledge items (spec 7.1 and 15.1).

RFP drafts, proposal evaluation reports and bidder feedback are produced by
the RFP and proposal contexts from registered data (no model). Spec 7.1 lists
them as knowledge and spec 15.1 asks that a generated RFP is stored as a
knowledge item linked to its origin issue. ``GeneratedDocument`` is the
neutral shape those contexts hand over (through their ACLs); the knowledge
context turns it into a ``KnowledgeItem`` with the normal version lifecycle:

* ``subject_domain`` is the kind (``rfp``, ``proposal_evaluation``,
  ``feedback``), like ``doc_type`` for ingested files;
* one chunk per non-empty section;
* the version metadata keeps the kind, the origin issues, the source
  references and the producing context's ids;
* the content hash plays the role of the file SHA-256, so recording the same
  text again is a no-op and a changed text becomes the next minor version.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from hashlib import sha256

from rag_core.knowledge.domain.model import KnowledgeChunk
from rag_core.shared_kernel.confidentiality import Confidentiality
from rag_core.shared_kernel.errors import InvariantError
from rag_core.shared_kernel.identifiers import DocumentId, IssueId, NodeIdentifier
from rag_core.shared_kernel.language import LanguageCode

__all__ = ["GeneratedDocument", "GeneratedKind", "derived_document_id"]

_SLUG_RE = re.compile(r"[^a-z0-9_]+")


class GeneratedKind(StrEnum):
    RFP = "rfp"
    PROPOSAL_EVALUATION = "proposal_evaluation"
    FEEDBACK = "feedback"


def derived_document_id(prefix: str, *parts: str) -> str:
    """Stable ``AR-<PREFIX>-NNNN-NNNN`` id from the given parts (like promoted answers)."""
    digest = sha256("\n".join(parts).encode("utf-8")).hexdigest()
    a = int(digest[0:4], 16) % 10000
    b = int(digest[4:8], 16) % 10000
    return str(DocumentId(f"AR-{prefix}-{a:04d}-{b:04d}"))


@dataclass(frozen=True)
class GeneratedDocument:
    document_id: str
    kind: GeneratedKind
    language: str
    title: str
    owning_node: str
    sections: tuple[tuple[str, str], ...]
    origin_issues: tuple[str, ...] = ()
    source_refs: tuple[str, ...] = ()
    confidentiality: str = Confidentiality.INTERNAL.value
    metadata: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        DocumentId(self.document_id)
        NodeIdentifier(self.owning_node)
        LanguageCode.parse(self.language)
        Confidentiality(self.confidentiality)
        for issue in self.origin_issues:
            IssueId(issue)
        if not self.title.strip():
            raise InvariantError(f"{self.document_id}: title is required")
        if not any(text.strip() for _, text in self.sections):
            raise InvariantError(f"{self.document_id}: generated document has no text")

    @property
    def language_code(self) -> LanguageCode:
        return LanguageCode.parse(self.language)

    @property
    def content_sha256(self) -> str:
        body = "\n\n".join(f"## {name}\n{text.strip()}" for name, text in self.sections)
        return sha256(f"{self.title}\n{body}".encode()).hexdigest()

    def chunks(self) -> list[KnowledgeChunk]:
        out: list[KnowledgeChunk] = []
        for name, text in self.sections:
            if not text.strip():
                continue
            order = len(out) + 1
            section = _SLUG_RE.sub("_", name.strip().lower()).strip("_") or "text"
            out.append(
                KnowledgeChunk(
                    chunk_id=f"{self.document_id}#c{order:04d}",
                    order=order,
                    text=text.strip(),
                    heading_path=f"{self.kind.value}/{section}",
                    section=section,
                )
            )
        return out

    def version_metadata(self) -> dict[str, object]:
        return {
            **self.metadata,
            "knowledge_type": self.kind.value,
            "generated": True,
            "title": self.title,
            "origin_issues": list(self.origin_issues),
            "source_refs": list(self.source_refs),
            "content_sha256": self.content_sha256,
        }
