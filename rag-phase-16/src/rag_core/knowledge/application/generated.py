"""Record generated RFPs, evaluation reports and feedback as knowledge items."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from rag_core.knowledge.domain.generated import GeneratedDocument
from rag_core.knowledge.domain.model import KnowledgeItem, VersionTag
from rag_core.knowledge.domain.repositories import KnowledgeItemRepository
from rag_core.shared_kernel.confidentiality import Confidentiality
from rag_core.shared_kernel.events import DomainEvent
from rag_core.shared_kernel.identifiers import DocumentId, NodeIdentifier


@dataclass(frozen=True)
class RecordOutcome:
    document_id: str
    language: str
    kind: str
    action: str  # registered | added_language | unchanged | new_version
    version: str
    origin_issues: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "document_id": self.document_id,
            "language": self.language,
            "kind": self.kind,
            "action": self.action,
            "version": self.version,
            "origin_issues": list(self.origin_issues),
        }


class GeneratedKnowledgeRecorder:
    """Uses the KnowledgeItem lifecycle; the content hash stands in for the file hash."""

    def __init__(self, repository: KnowledgeItemRepository) -> None:
        self.repository = repository

    def record(self, doc: GeneratedDocument) -> RecordOutcome:
        language = doc.language_code
        document_id = DocumentId(doc.document_id)
        chunks = doc.chunks()
        item = self.repository.find_by_document(document_id)
        if item is None:
            item = KnowledgeItem.register(
                document_id=document_id,
                owning_node=NodeIdentifier(doc.owning_node),
                confidentiality=Confidentiality(doc.confidentiality),
                subject_domain=doc.kind.value,
                language=language,
                version=VersionTag(1, 0),
                chunks=chunks,
                file_sha256=doc.content_sha256,
            )
            action, version = "registered", item.active_version(language)
        elif item.latest_tag(language) is None:
            version = item.add_version(
                VersionTag(1, 0), language, chunks, file_sha256=doc.content_sha256
            )
            action = "added_language"
        else:
            new = item.reingest(language, doc.content_sha256, chunks)
            if new is None:
                active = item.active_version(language)
                return RecordOutcome(
                    doc.document_id, language.value, doc.kind.value, "unchanged",
                    str(active.tag), doc.origin_issues,
                )
            action, version = "new_version", new
        version.metadata.update(doc.version_metadata())
        item.events.append(
            DomainEvent(
                "GeneratedKnowledgeRecorded",
                {
                    "document_id": doc.document_id,
                    "kind": doc.kind.value,
                    "language": language.value,
                    "version": str(version.tag),
                    "origin_issues": list(doc.origin_issues),
                },
            )
        )
        self.repository.save(item)
        return RecordOutcome(
            doc.document_id, language.value, doc.kind.value, action,
            str(version.tag), doc.origin_issues,
        )

    def record_all(self, docs: Iterable[GeneratedDocument]) -> list[RecordOutcome]:
        return [self.record(d) for d in docs]
