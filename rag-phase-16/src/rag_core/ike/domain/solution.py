"""Possible answer / solution for an issue (spec 12.5).

``PossibleSolution`` puts together what the core can say about solving one
issue, each part from an existing source:

==========================  ===================================================
part                        source
==========================  ===================================================
direct answer + citations   node-scoped Q&A (Phase 8) through ``GroundedAnswerPort``;
                            kept only when the answer is grounded (verified
                            citations, all facts supported) and, if a judge ran,
                            accepted
confidence / judge score    the Q&A retrieval confidence and the judge verdict
solution path               the IKE digest (Phase 9): one step per sub-issue,
                            ordered by dependencies, with a rule-based action
research needed             IKE knowledge lacks + research gaps passed in
suggested executor          lead and collaborators on the IKE graph
known limits                reserved decisions, blockers, missing executors,
                            knowledge lacks, conflicting documents, refusals
related unresolved issues   related / similar / duplicate issues that are open
insufficient knowledge      a fixed statement (fa + en) when there is no
                            grounded answer
==========================  ===================================================

No text is generated here: the direct answer is the Q&A text as returned,
every other part is copied or derived by rules. Nothing is guessed when the
knowledge is missing; the result says so.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from rag_core.ike.domain.summary import IssueDigest, SubItemDigest

__all__ = [
    "CLOSED_STATUSES",
    "INSUFFICIENT_EN",
    "INSUFFICIENT_FA",
    "GroundedAnswer",
    "KnownLimit",
    "PossibleSolution",
    "ResearchNeed",
    "SolutionStatus",
    "SolutionStep",
    "SolutionVerdict",
    "StepAction",
    "SuggestedExecutor",
    "assemble_solution",
]

CLOSED_STATUSES = frozenset({"resolved", "closed", "cancelled", "rejected", "duplicate"})

INSUFFICIENT_EN = (
    "The knowledge base does not hold enough sourced knowledge to propose an "
    "answer for {issue}. No answer is given; see the research needed and the "
    "known limits."
)
INSUFFICIENT_FA = (
    "دانش مستند کافی برای پیشنهاد پاسخ به {issue} در پایگاه دانش وجود ندارد. "
    "پاسخی ارائه نمی‌شود؛ پژوهش لازم و محدودیت‌های شناخته‌شده را ببینید."
)


class SolutionStatus(StrEnum):
    PROPOSED = "proposed"  # grounded (and accepted) direct answer
    INSUFFICIENT_KNOWLEDGE = "insufficient_knowledge"


class StepAction(StrEnum):
    DONE = "done"
    UNBLOCK = "unblock"  # wait for / resolve the blocking sub-issues first
    DECISION = "decision"  # reserved decision of the upper layer
    FILL_KNOWLEDGE = "fill_knowledge"  # close the knowledge lacks first
    ASSIGN_EXECUTOR = "assign_executor"
    PROCEED = "proceed"  # deliver the acceptance output


@dataclass(frozen=True)
class SolutionVerdict:
    judge: str
    total: int
    out_of: int
    accepted: bool
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "judge": self.judge,
            "total": self.total,
            "out_of": self.out_of,
            "accepted": self.accepted,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class GroundedAnswer:
    """What the Q&A port returns (an ACL turns a Phase 8 ``QaAnswer`` into this)."""

    status: str  # answered | insufficient_context | not_found_in_scope | out_of_scope
    text: str = ""
    citations: tuple[str, ...] = ()  # verified citation labels
    grounded: bool = False
    confidence: float | None = None
    escalation: str = ""  # node to ask when the evidence is outside the scope
    verdict: SolutionVerdict | None = None

    @property
    def usable(self) -> bool:
        return (
            self.status == "answered"
            and self.grounded
            and bool(self.citations)
            and (self.verdict is None or self.verdict.accepted)
        )


@dataclass(frozen=True)
class SolutionStep:
    order: int
    item_id: str
    title: str
    owner_node: str
    status: str
    action: StepAction
    after: tuple[str, ...] = ()  # blocking / dependency sub-issues still open
    lead: str = ""
    acceptance: str = ""
    knowledge: tuple[str, ...] = ()
    title_fa: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "order": self.order,
            "item_id": self.item_id,
            "title": self.title,
            "title_fa": self.title_fa,
            "owner_node": self.owner_node,
            "status": self.status,
            "action": self.action.value,
            "after": list(self.after),
            "lead": self.lead,
            "acceptance": self.acceptance,
            "knowledge": list(self.knowledge),
        }


@dataclass(frozen=True)
class ResearchNeed:
    subject: str  # sub-issue or issue id
    target: str  # missing document / topic / gap id
    kind: str  # knowledge_lack | research_gap
    note: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"subject": self.subject, "target": self.target, "kind": self.kind, "note": self.note}


@dataclass(frozen=True)
class SuggestedExecutor:
    item_id: str
    executor_id: str
    role: str  # lead | collaborator
    name_en: str = ""
    name_fa: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "item_id": self.item_id,
            "executor_id": self.executor_id,
            "role": self.role,
            "name_en": self.name_en,
            "name_fa": self.name_fa,
        }


@dataclass(frozen=True)
class KnownLimit:
    code: str  # decision_reserved | blocked | no_executor | knowledge_lack | conflict | answer_*
    subject: str
    detail: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "subject": self.subject, "detail": self.detail}


@dataclass(frozen=True)
class PossibleSolution:
    issue_id: str
    question: str
    status: SolutionStatus
    direct_answer: str = ""
    answer_status: str = ""
    citations: tuple[str, ...] = ()
    confidence: float | None = None
    judge: SolutionVerdict | None = None
    solution_path: tuple[SolutionStep, ...] = ()
    research_needed: tuple[ResearchNeed, ...] = ()
    suggested_executors: tuple[SuggestedExecutor, ...] = ()
    known_limits: tuple[KnownLimit, ...] = ()
    related_unresolved: tuple[str, ...] = ()
    insufficient: dict[str, str] = field(default_factory=dict)  # language -> statement

    @property
    def sufficient(self) -> bool:
        return self.status is SolutionStatus.PROPOSED

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "question": self.question,
            "status": self.status.value,
            "direct_answer": self.direct_answer,
            "answer_status": self.answer_status,
            "citations": list(self.citations),
            "confidence": self.confidence,
            "judge": self.judge.to_dict() if self.judge else None,
            "solution_path": [s.to_dict() for s in self.solution_path],
            "research_needed": [r.to_dict() for r in self.research_needed],
            "suggested_executors": [e.to_dict() for e in self.suggested_executors],
            "known_limits": [k.to_dict() for k in self.known_limits],
            "related_unresolved": list(self.related_unresolved),
            "insufficient": dict(self.insufficient),
        }


# ---------------------------------------------------------------- rules


def _open_blockers(item: SubItemDigest, status_of: Mapping[str, str]) -> tuple[str, ...]:
    after = dict.fromkeys([*item.blocked_by, *item.depends_on])
    return tuple(a for a in after if status_of.get(a, "") not in CLOSED_STATUSES)


def _action(item: SubItemDigest, after: tuple[str, ...]) -> StepAction:
    if item.status in CLOSED_STATUSES:
        return StepAction.DONE
    if after:
        return StepAction.UNBLOCK
    if item.acceptance == "board":
        return StepAction.DECISION
    if item.lacks:
        return StepAction.FILL_KNOWLEDGE
    if item.lead is None and not item.collaborators:
        return StepAction.ASSIGN_EXECUTOR
    return StepAction.PROCEED


def solution_path(d: IssueDigest) -> tuple[SolutionStep, ...]:
    """Open sub-issues in dependency order (blockers first), closed ones last."""
    status_of = {i.item_id: i.status for i in d.items}
    by_id = {i.item_id: i for i in d.items}
    placed: list[str] = []
    pending = [i.item_id for i in d.items if i.status not in CLOSED_STATUSES]
    while pending:
        ready = [
            p for p in pending
            if all(a in placed or a not in pending for a in _open_blockers(by_id[p], status_of))
        ] or pending[:1]  # a cycle: keep the original order
        placed.append(ready[0])
        pending.remove(ready[0])
    placed += [i.item_id for i in d.items if i.status in CLOSED_STATUSES]
    steps: list[SolutionStep] = []
    for n, item_id in enumerate(placed, start=1):
        item = by_id[item_id]
        after = _open_blockers(item, status_of)
        steps.append(
            SolutionStep(
                order=n,
                item_id=item_id,
                title=item.title,
                title_fa=item.title_fa,
                owner_node=item.owner_node,
                status=item.status,
                action=_action(item, after),
                after=after,
                lead=item.lead or "",
                acceptance=item.acceptance,
                knowledge=item.knowledge,
            )
        )
    return tuple(steps)


def suggested_executors(
    d: IssueDigest, names: Mapping[str, tuple[str, str]] | None = None
) -> tuple[SuggestedExecutor, ...]:
    names = names or {}
    out: list[SuggestedExecutor] = []
    for item in d.items:
        if item.status in CLOSED_STATUSES:
            continue
        people = ([(item.lead, "lead")] if item.lead else []) + [
            (c, "collaborator") for c in item.collaborators
        ]
        for executor_id, role in people:
            en, fa = names.get(executor_id, ("", ""))
            out.append(SuggestedExecutor(item.item_id, executor_id, role, en, fa))
    return tuple(out)


def research_needed(
    d: IssueDigest, gaps: Iterable[ResearchNeed] = ()
) -> tuple[ResearchNeed, ...]:
    needs = [
        ResearchNeed(item.item_id, target, "knowledge_lack", note)
        for item in d.items
        if item.status not in CLOSED_STATUSES
        for target, note in item.lacks
    ]
    needs += list(gaps)
    seen: dict[tuple[str, str, str], ResearchNeed] = {}
    for n in needs:
        seen.setdefault((n.subject, n.target, n.kind), n)
    return tuple(seen.values())


def known_limits(
    d: IssueDigest, steps: Sequence[SolutionStep], answer: GroundedAnswer | None
) -> tuple[KnownLimit, ...]:
    out: list[KnownLimit] = []
    for s in steps:
        if s.action is StepAction.DONE:
            continue
        if s.acceptance == "board":
            out.append(KnownLimit("decision_reserved", s.item_id, "upper-layer decision"))
        if s.after:
            out.append(KnownLimit("blocked", s.item_id, ", ".join(s.after)))
        if s.action is StepAction.ASSIGN_EXECUTOR:
            out.append(KnownLimit("no_executor", s.item_id))
    for item in d.items:
        if item.status not in CLOSED_STATUSES and item.lacks:
            out.append(
                KnownLimit("knowledge_lack", item.item_id, ", ".join(t for t, _ in item.lacks))
            )
    for a, b in d.conflicts:
        out.append(KnownLimit("conflict", a, b))
    if answer is not None and not answer.usable:
        if answer.status != "answered":
            detail = answer.escalation and f"ask {answer.escalation}"
            out.append(KnownLimit(f"answer_{answer.status}", d.issue.issue_id, detail or ""))
        elif not (answer.grounded and answer.citations):
            out.append(KnownLimit("answer_not_grounded", d.issue.issue_id))
        elif answer.verdict is not None and not answer.verdict.accepted:
            v = answer.verdict
            out.append(
                KnownLimit("answer_rejected_by_judge", d.issue.issue_id, f"{v.total}/{v.out_of}")
            )
    elif answer is None:
        out.append(KnownLimit("answer_not_requested", d.issue.issue_id))
    return tuple(out)


def related_unresolved(
    d: IssueDigest, issue_statuses: Mapping[str, str] | None = None
) -> tuple[str, ...]:
    """Related, similar and duplicate issues that are known and not closed."""
    statuses = issue_statuses or {}
    issue = d.issue
    ids = [*issue.related_issues, *(i for i, _ in d.similar_issues)]
    if issue.duplicate_of:
        ids.append(issue.duplicate_of)
    out = [
        i for i in dict.fromkeys(ids)
        if i != issue.issue_id and i in statuses and statuses[i] not in CLOSED_STATUSES
    ]
    return tuple(out)


def assemble_solution(
    d: IssueDigest,
    question: str,
    answer: GroundedAnswer | None,
    *,
    names: Mapping[str, tuple[str, str]] | None = None,
    gaps: Iterable[ResearchNeed] = (),
    issue_statuses: Mapping[str, str] | None = None,
) -> PossibleSolution:
    steps = solution_path(d)
    usable = answer is not None and answer.usable
    issue_id = d.issue.issue_id
    return PossibleSolution(
        issue_id=issue_id,
        question=question,
        status=SolutionStatus.PROPOSED if usable else SolutionStatus.INSUFFICIENT_KNOWLEDGE,
        direct_answer=answer.text.strip() if usable and answer else "",
        answer_status=answer.status if answer else "",
        citations=answer.citations if usable and answer else (),
        confidence=answer.confidence if answer else None,
        judge=answer.verdict if answer else None,
        solution_path=steps,
        research_needed=research_needed(d, gaps),
        suggested_executors=suggested_executors(d, names),
        known_limits=known_limits(d, steps, answer),
        related_unresolved=related_unresolved(d, issue_statuses),
        insufficient={}
        if usable
        else {
            "en": INSUFFICIENT_EN.format(issue=issue_id),
            "fa": INSUFFICIENT_FA.format(issue=issue_id),
        },
    )
