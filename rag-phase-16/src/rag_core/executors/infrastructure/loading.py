"""Load the executor registry JSON from disk and validate it."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rag_core.executors.application.services import validate_executor_records
from rag_core.executors.domain.model import Executor
from rag_core.executors.domain.ports import TeamDirectory
from rag_core.executors.domain.validation import ExecutorValidationReport
from rag_core.executors.infrastructure.memory import InMemoryExecutorRepository
from rag_core.executors.infrastructure.registry_json import JsonExecutorRegistry


@dataclass
class LoadedExecutors:
    executors: list[Executor]
    report: ExecutorValidationReport

    def repository(self) -> InMemoryExecutorRepository:
        return InMemoryExecutorRepository(self.executors)


def load_executor_registry(directory: Path, teams: TeamDirectory) -> LoadedExecutors:
    """Validate raw records first; only a clean registry becomes aggregates."""
    executors, report = validate_executor_records(JsonExecutorRegistry(directory), teams)
    return LoadedExecutors(executors, report)
