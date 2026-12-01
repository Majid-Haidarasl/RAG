"""Anti-corruption layer: Phase 7 issues → IKE ``IssueView`` / ``SubItemView``.

The only module of the IKE context that imports ``issues``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from rag_core.ike.domain.views import IssueView, SubItemView
from rag_core.issues.domain.model import Issue, SubIssue
from rag_core.issues.domain.progress import (
    ProgressConfig,
    ProgressEvidence,
    factor_progress,
)


def sub_item_view(
    sub: SubIssue, executor_ids: Sequence[str] | None = None
) -> SubItemView:
    return SubItemView(
        item_id=str(sub.identifier),
        code=sub.code,
        title=sub.title,
        owner_node=str(sub.owner_node) if sub.owner_node else "",
        status=sub.status.value,
        title_fa=sub.title_fa,
        scope=sub.scope,
        supporting_nodes=tuple(str(n) for n in sub.supporting_nodes),
        related_documents=tuple(str(d) for d in sub.related_documents),
        depends_on=tuple(sub.depends_on),
        acceptance_output=sub.acceptance_output,
        reserved_decision=sub.reserved_decision,
        executor_ids=tuple(executor_ids or ()),
    )


def recorded_progress(
    issue: Issue,
    *,
    executor_mapped: bool = False,
    config: ProgressConfig | None = None,
) -> int:
    """Recorded physical progress (AR-ISS-024: 62%) when present, else the spec 14.1 factors."""
    if issue.explicit_progress is not None:
        return int(issue.explicit_progress)
    evidence = ProgressEvidence(executor_mapped=executor_mapped)
    return int(factor_progress(issue, evidence, config).progress)


def issue_view(
    issue: Issue,
    executor_ids_by_item: Mapping[str, Sequence[str]] | None = None,
) -> IssueView:
    by_item = executor_ids_by_item or {}
    return IssueView(
        issue_id=str(issue.identifier),
        title=issue.title,
        owner_node=str(issue.owning_node),
        status=issue.status.value,
        progress_percent=recorded_progress(
            issue, executor_mapped=any(by_item.values())
        ),
        title_fa=issue.title_fa,
        customer=issue.customer,
        contract_ref=str(issue.contract_ref) if issue.contract_ref else "",
        related_documents=tuple(str(d) for d in issue.related_documents),
        reserved_decision=issue.is_reserved_decision,
        related_issues=tuple(str(r) for r in issue.related_issues),
        duplicate_of=str(issue.duplicate_of) if issue.duplicate_of else None,
        sub_items=tuple(
            sub_item_view(s, by_item.get(str(s.identifier)))
            for s in sorted(issue.subissues, key=lambda s: s.position)
        ),
    )
