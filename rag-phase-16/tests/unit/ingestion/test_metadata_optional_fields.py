"""Optional glossary metadata fields: schema + builder (null unless sourced)."""

from pathlib import Path

import pytest

from rag_core.ingestion.application.metadata import build_metadata, validate_metadata
from rag_core.shared_kernel.language import LanguageCode
from tests.fixtures.ingestion.builders import write_sample_docx

pytestmark = pytest.mark.ingestion

REPO = Path(__file__).resolve().parents[3]


def test_builder_emits_null_optional_glossary_fields(tmp_path: Path) -> None:
    path = write_sample_docx(tmp_path / "fa" / "AR-HR-005-leave.docx")
    record = build_metadata(
        document_id="AR-HR-005",
        path=path,
        language=LanguageCode.FA,
        file_sha256="a" * 64,
        byte_size=path.stat().st_size,
        file_format="docx",
        page_count=0,
        is_scanned=False,
        chunk_count=1,
        char_count=10,
        repo_root=REPO,
    )
    for key in (
        "subdomain",
        "author",
        "priority",
        "target_transfer_layer",
        "suggested_detail_level",
    ):
        assert key in record
        assert record[key] is None
    validate_metadata(record, repo_root=REPO)


def test_builder_keeps_real_author_passthrough(tmp_path: Path) -> None:
    path = write_sample_docx(tmp_path / "fa" / "AR-HR-005-leave.docx")
    record = build_metadata(
        document_id="AR-HR-005",
        path=path,
        language=LanguageCode.FA,
        file_sha256="b" * 64,
        byte_size=path.stat().st_size,
        file_format="docx",
        page_count=0,
        is_scanned=False,
        chunk_count=1,
        char_count=10,
        author="Registry Author",
        repo_root=REPO,
    )
    assert record["author"] == "Registry Author"
    assert record["subdomain"] is None
    validate_metadata(record, repo_root=REPO)
