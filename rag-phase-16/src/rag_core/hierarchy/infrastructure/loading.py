"""Load the CSV registry from disk and validate it (composition of the Phase 6 use case)."""

from __future__ import annotations

from pathlib import Path

from rag_core.hierarchy.application.workflows import LoadedRegistry, validate_registry
from rag_core.hierarchy.infrastructure.registry_csv import CsvRegistryLoader


def load_and_validate(
    registry_dir: Path, catalog: dict[str, tuple[str, str]] | None = None
) -> LoadedRegistry:
    """Validate raw rows first; only a clean registry is turned into the aggregate."""
    return validate_registry(CsvRegistryLoader(registry_dir), catalog)
