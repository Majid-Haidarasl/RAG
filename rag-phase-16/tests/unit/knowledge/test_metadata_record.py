"""MetadataRecord wrapper used by the knowledge lifecycle."""

from pathlib import Path

import pytest

from rag_core.ingestion.infrastructure.pipeline import ingest_file
from rag_core.knowledge.application.lifecycle import KnowledgeLifecycleService
from rag_core.knowledge.domain.metadata import MetadataRecord
from rag_core.knowledge.infrastructure.memory import InMemoryKnowledgeItemRepository
from tests.fixtures.ingestion.builders import write_sample_docx

pytestmark = pytest.mark.ingestion

REPO = Path(__file__).resolve().parents[3]


def test_metadata_record_from_dict_and_as_dict() -> None:
    record = MetadataRecord.from_dict({"id": "AR-HR-005", "author": None})
    assert record.get("id") == "AR-HR-005"
    assert record.as_dict()["author"] is None


def test_lifecycle_uses_metadata_record(tmp_path: Path) -> None:
    path = write_sample_docx(tmp_path / "fa" / "AR-HR-005-leave.docx")
    doc = ingest_file(path, repo_root=REPO)
    wrapped = MetadataRecord.from_dict(doc.metadata)
    assert wrapped.get("id") == "AR-HR-005"
    outcome = KnowledgeLifecycleService(InMemoryKnowledgeItemRepository()).ingest(doc)
    assert outcome.action == "registered"
    assert outcome.document_id == "AR-HR-005"
