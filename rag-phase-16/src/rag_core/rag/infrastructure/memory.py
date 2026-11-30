"""Compatibility import: the in-memory chunk store lives in ``rag.domain.memory_store``."""

from __future__ import annotations

from rag_core.rag.domain.memory_store import InMemoryChunkStore

__all__ = ["InMemoryChunkStore"]
