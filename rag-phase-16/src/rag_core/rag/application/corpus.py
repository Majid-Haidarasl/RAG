"""Compatibility re-export for ``rag-app/api`` (kept unchanged by project decision).

The corpus loader reads files and settings, so it lives in
``rag_core.rag.infrastructure.corpus``. Core code imports it from there; this
module is the one allow-listed application → infrastructure import
(``tests/unit/hardening/test_no_domain_infra_imports.py``).
"""

from __future__ import annotations

from rag_core.rag.infrastructure.corpus import (
    CORPUS_EFFECTIVE,
    FORMATS,
    CorpusIndexInput,
    build_corpus_records,
    load_scope,
)

__all__ = [
    "CORPUS_EFFECTIVE",
    "FORMATS",
    "CorpusIndexInput",
    "build_corpus_records",
    "load_scope",
]
