"""Spec 7.7: duplicate knowledge items with different metadata."""

from dataclasses import replace

import pytest

from rag_core.knowledge.domain.dedup import (
    DEDUP_METADATA_FIELDS,
    DedupConfig,
    DuplicateFinder,
    metadata_items,
)
from tests.fixtures.knowledge.factories import LOREM_EN, LOREM_FA, record

pytestmark = [pytest.mark.knowledge, pytest.mark.dedup]

ON = DedupConfig(compare_metadata=True)


def _meta(**values):
    return metadata_items(values, DEDUP_METADATA_FIELDS)


def test_same_text_different_owner_and_id_is_reported() -> None:
    a = replace(
        record("a", LOREM_EN, doc="AR-HW-012"),
        version="1.0",
        metadata=_meta(owning_node="N-HW", confidentiality="internal"),
    )
    b = replace(
        record("b", LOREM_EN, doc="AR-SW-017"),
        version="1.0",
        metadata=_meta(owning_node="N-SW", confidentiality="internal"),
    )
    rep = DuplicateFinder(ON).find([a, b])
    assert len(rep.metadata_duplicates) == 1
    dup = rep.metadata_duplicates[0]
    assert dup.kind == "exact" and (dup.left, dup.right) == ("a", "b")
    assert dup.fields == ("document_id", "owning_node")
    assert ("owning_node", "N-HW", "N-SW") in dup.differences
    data = rep.to_dict()
    assert data["metadata_duplicate_count"] == 1
    assert data["metadata_duplicates"][0]["differences"][1] == {
        "field": "owning_node",
        "left": "N-HW",
        "right": "N-SW",
    }


def test_same_document_different_version_is_reported() -> None:
    a = replace(record("a", LOREM_EN, doc="AR-HW-012"), version="1.0")
    b = replace(record("b", LOREM_EN, doc="AR-HW-012"), version="1.1")
    rep = DuplicateFinder(ON).find([a, b])
    assert [d.fields for d in rep.metadata_duplicates] == [("version",)]


def test_rendition_with_same_metadata_is_not_reported() -> None:
    meta = _meta(owning_node="N-HW", title_en="Repair desk")
    a = replace(record("a.docx", LOREM_EN, doc="AR-HW-012"), file_format="docx", metadata=meta)
    b = replace(record("a.pdf", LOREM_EN, doc="AR-HW-012"), file_format="pdf", metadata=meta)
    rep = DuplicateFinder(ON).find([a, b])
    assert len(rep.exact_groups) == 1 and rep.metadata_duplicates == []


def test_near_duplicate_with_different_class_is_reported() -> None:
    edited = LOREM_EN.replace("every incoming laptop", "each incoming laptop")
    a = replace(record("a", LOREM_EN, doc="AR-HW-012"), metadata=_meta(doc_type="policy"))
    b = replace(record("b", edited, doc="AR-HW-013"), metadata=_meta(doc_type="procedure"))
    rep = DuplicateFinder(ON).find([a, b])
    assert rep.near_pairs and rep.metadata_duplicates
    assert rep.metadata_duplicates[0].kind == "near"
    assert "doc_type" in rep.metadata_duplicates[0].fields


def test_bilingual_pair_is_never_a_metadata_duplicate() -> None:
    a = record("fa", LOREM_FA, doc="AR-HW-012", lang="fa")
    b = record("en", LOREM_EN, doc="AR-HW-012", lang="en")
    assert DuplicateFinder(ON).find([a, b]).metadata_duplicates == []


def test_off_by_default() -> None:
    a = record("a", LOREM_EN, doc="AR-HW-012")
    b = record("b", LOREM_EN, doc="AR-SW-017")
    rep = DuplicateFinder().find([a, b])
    assert rep.exact_groups and rep.metadata_duplicates == []


def test_metadata_items_skips_empty_values() -> None:
    assert metadata_items(
        {"owning_node": "N-HW", "title_en": "", "title_fa": None, "other": "x"},
        DEDUP_METADATA_FIELDS,
    ) == (("owning_node", "N-HW"),)
