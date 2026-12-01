"""Anti-corruption layer: Phase 7 issues → executors ``ReferralRequest``.

The only module of the executors context that imports ``issues``. It also
implements the issues ``ExecutorSuggester`` port for intake (spec 12.1). A
sub-issue becomes one request (owner node, supporting nodes, related
documents, English title + scope + acceptance output as matching text).
An issue without sub-issues becomes one request for the whole issue
(owner node, affected nodes as supporting nodes).
"""

from __future__ import annotations

from collections.abc import Sequence

from rag_core.executors.domain.matching import ExecutorMatcher, ReferralRequest
from rag_core.executors.domain.model import Executor
from rag_core.issues.domain.decomposition import SubIssueDraft
from rag_core.issues.domain.model import Issue, SubIssue
from rag_core.issues.domain.suggestions import ExecutorSuggestion


def request_for_subissue(sub: SubIssue) -> ReferralRequest:
    text = " ".join(p for p in (sub.title, sub.scope, sub.acceptance_output) if p)
    return ReferralRequest(
        item_id=str(sub.identifier),
        owner_node=str(sub.owner_node) if sub.owner_node else "",
        supporting_nodes=tuple(str(n) for n in sub.supporting_nodes),
        related_documents=tuple(str(d) for d in sub.related_documents),
        text=text,
        reserved_decision=sub.reserved_decision,
        named_executors=tuple(sub.executors),
    )


def request_for_issue(issue: Issue) -> ReferralRequest:
    return ReferralRequest(
        item_id=str(issue.identifier),
        owner_node=str(issue.owning_node),
        supporting_nodes=tuple(
            str(n) for n in issue.affected_nodes if n != issue.owning_node
        ),
        related_documents=tuple(
            str(d) for d in issue.related_documents if str(d) != str(issue.identifier)
        ),
        text=" ".join(p for p in (issue.title, issue.description) if p),
        reserved_decision=issue.is_reserved_decision,
    )


def requests_for_drafts(
    issue: Issue, drafts: Sequence[SubIssueDraft]
) -> list[ReferralRequest]:
    """Requests for planned (not yet applied) sub-issues of a new issue."""
    return [
        request_for_subissue(d.to_subissue(issue.identifier, pos))
        for pos, d in enumerate(drafts, start=1)
    ]


class MatcherExecutorSuggester:
    """``issues`` ``ExecutorSuggester`` port backed by the AR-EXE-023 matcher.

    Planned sub-issues get their own candidates (spec 12.2); otherwise the
    issue's sub-issues, or the issue itself, are matched. Only eligible
    matches (lead candidate or collaborator) are suggested, ``per_item`` each.
    """

    def __init__(
        self,
        executors: list[Executor],
        matcher: ExecutorMatcher | None = None,
        *,
        per_item: int = 3,
    ) -> None:
        self.executors = list(executors)
        self.matcher = matcher or ExecutorMatcher()
        self.per_item = per_item

    def suggest(
        self, issue: Issue, drafts: Sequence[SubIssueDraft] = ()
    ) -> list[ExecutorSuggestion]:
        requests = (
            requests_for_drafts(issue, drafts) if drafts else referral_requests(issue)
        )
        out: list[ExecutorSuggestion] = []
        for request in requests:
            plan = self.matcher.plan(self.executors, request)
            for m in plan.recommended[: self.per_item]:
                out.append(
                    ExecutorSuggestion(
                        executor_id=m.executor_id,
                        name=m.display_name,
                        score=m.score,
                        item_id=request.item_id,
                        role=m.role.value,
                        matched_terms=m.matched_terms,
                    )
                )
        return out


def referral_requests(issue: Issue) -> list[ReferralRequest]:
    """One request per sub-issue (in position order), or one for a flat issue."""
    if issue.subissues:
        return [
            request_for_subissue(s)
            for s in sorted(issue.subissues, key=lambda s: s.position)
        ]
    return [request_for_issue(issue)]
