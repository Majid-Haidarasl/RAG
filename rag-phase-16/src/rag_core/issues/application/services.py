"""Phase 7 use cases: register / compare / decompose / position issues."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from rag_core.issues.domain.comparison import (
    ComparisonConfig,
    ComparisonResult,
    IssueComparator,
    IssueProfile,
    MatchLabel,
)
from rag_core.issues.domain.decomposition import RuleBasedDecomposer, SubIssueDraft
from rag_core.issues.domain.model import Issue, RelativePosition
from rag_core.issues.domain.ports import (
    ExecutorSuggester,
    IssueDecomposer,
    OrgDirectory,
)
from rag_core.issues.domain.repositories import IssueRepository
from rag_core.issues.domain.suggestions import IntakeSuggester, IntakeSuggestions
from rag_core.issues.domain.validation import (
    IssueRegistryValidator,
    IssueValidationReport,
)
from rag_core.shared_kernel.errors import InvariantError
from rag_core.shared_kernel.events import DomainEvent


def corpus_document_ids() -> set[str]:
    from rag_core.ingestion.domain.catalog import CATALOG

    return set(CATALOG)


@dataclass
class LoadedIssues:
    issues: list[Issue]
    report: IssueValidationReport
    samples: list[dict]


class IssueRecordSource(Protocol):
    """Port: raw issue records, the loader for clean records, and sample requests."""

    def records(self) -> list[dict]: ...
    def load(self, records: list[dict]) -> list[Issue]: ...
    def samples(self) -> list[dict]: ...


def validate_issue_records(source: IssueRecordSource, org: OrgDirectory) -> LoadedIssues:
    """Validate raw records first; only a clean registry becomes aggregates."""
    records = source.records()
    report = IssueRegistryValidator(org, corpus_document_ids()).validate(records)
    issues = source.load(records) if report.ok else []
    return LoadedIssues(issues, report, source.samples())


@dataclass
class IntakeOutcome:
    issue: Issue
    comparison: ComparisonResult
    registered: bool
    position: RelativePosition
    references: ComparisonResult | None = None  # spec 12.4 answers / projects / challenges
    suggestions: IntakeSuggestions | None = None  # spec 12.1 category / priority / executors


class IssueService:
    def __init__(
        self,
        repository: IssueRepository,
        directory: OrgDirectory,
        comparator: IssueComparator | None = None,
        decomposer: IssueDecomposer | None = None,
        references: Sequence[IssueProfile] = (),
        suggester: IntakeSuggester | None = None,
        executor_suggester: ExecutorSuggester | None = None,
    ) -> None:
        self.suggester = suggester or IntakeSuggester()
        self.executor_suggester = executor_suggester
        self.references = list(references)
        self.repo = repository
        self.directory = directory
        self.comparator = comparator or IssueComparator()
        self.decomposer = decomposer or RuleBasedDecomposer(directory=directory)
        self.events: list[DomainEvent] = []

    @classmethod
    def with_comparison(
        cls,
        repository: IssueRepository,
        directory: OrgDirectory,
        comparison: ComparisonConfig,
        *,
        decomposer: IssueDecomposer | None = None,
    ) -> IssueService:
        """Build with an explicit comparison config (e.g. ``issues.comparison``)."""
        return cls(
            repository,
            directory,
            comparator=IssueComparator(comparison),
            decomposer=decomposer,
        )

    def compare(self, issue: Issue) -> ComparisonResult:
        return self.comparator.compare(issue, self.repo.all())

    def compare_references(self, issue: Issue) -> ComparisonResult:
        """Related prior answers, projects and challenges (spec 12.4)."""
        return self.comparator.compare_references(issue, self.references)

    def suggest(self, issue: Issue) -> IntakeSuggestions:
        """Suggested category, priority, sub-issues and executors; never applied."""
        drafts = () if issue.subissues else tuple(self.plan_subissues(issue))
        executors = (
            tuple(self.executor_suggester.suggest(issue, drafts))
            if self.executor_suggester is not None
            else ()
        )
        return IntakeSuggestions(
            category=self.suggester.category(issue),
            priority=self.suggester.priority(issue),
            executors=executors,
            subissues=tuple(d.code for d in drafts),
        )

    def intake(
        self, issue: Issue, *, register_duplicates: bool = False
    ) -> IntakeOutcome:
        """Validate nodes, compare with existing issues, register unless it is a duplicate."""
        issue.assert_nodes_exist(self.directory)
        if self.repo.exists(issue.identifier):
            raise InvariantError(f"{issue.identifier} already exists")
        result = self.compare(issue)
        registered = result.label is not MatchLabel.DUPLICATE or register_duplicates
        if registered:
            if result.label is MatchLabel.RELATED and result.best is not None:
                best_root = result.best.key.split("/")[0]
                if best_root not in {str(r) for r in issue.related_issues}:
                    from rag_core.shared_kernel.identifiers import IssueId

                    issue.related_issues = (*issue.related_issues, IssueId(best_root))
            self.repo.save(issue)
            self.events.append(
                DomainEvent(
                    "IssueRegistered",
                    {"issue_id": str(issue.identifier), "label": result.label.value},
                )
            )
        else:
            self.events.append(
                DomainEvent(
                    "DuplicateIssueDetected",
                    {
                        "issue_id": str(issue.identifier),
                        "duplicate_of": result.best.key if result.best else "",
                    },
                )
            )
        return IntakeOutcome(
            issue,
            result,
            registered,
            issue.relative_position(self.directory),
            self.compare_references(issue) if self.references else None,
            self.suggest(issue),
        )

    def plan_subissues(self, issue: Issue) -> list[SubIssueDraft]:
        return self.decomposer.decompose(issue)

    def decompose(self, issue: Issue) -> list:
        drafts = self.plan_subissues(issue)
        return RuleBasedDecomposer(directory=self.directory).apply(issue, drafts)

    def position(self, issue: Issue) -> RelativePosition:
        return issue.relative_position(self.directory)
