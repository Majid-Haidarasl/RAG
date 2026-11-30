"""Load the issue registry JSON from disk; build ``IssueService`` from ``config/rag.yaml``."""

from __future__ import annotations

from pathlib import Path

from rag_core.issues.application.services import (
    IssueService,
    LoadedIssues,
    validate_issue_records,
)
from rag_core.issues.domain.comparison import ComparisonConfig
from rag_core.issues.domain.ports import IssueDecomposer, OrgDirectory
from rag_core.issues.domain.repositories import IssueRepository
from rag_core.issues.infrastructure.registry_json import JsonIssueRegistry
from rag_core.rag.infrastructure.config import (
    RagSettings,
    comparison_config_from_settings,
)


def load_issue_registry(directory: Path, org: OrgDirectory) -> LoadedIssues:
    """Validate raw records first; only a clean registry becomes aggregates."""
    return validate_issue_records(JsonIssueRegistry(directory), org)


def issue_service_from_settings(
    repository: IssueRepository,
    directory: OrgDirectory,
    settings: RagSettings,
    *,
    decomposer: IssueDecomposer | None = None,
    comparison: ComparisonConfig | None = None,
) -> IssueService:
    """Build with ``issues.comparison`` from ``config/rag.yaml`` (via settings)."""
    config = comparison or comparison_config_from_settings(settings)
    return IssueService.with_comparison(
        repository, directory, config, decomposer=decomposer
    )
