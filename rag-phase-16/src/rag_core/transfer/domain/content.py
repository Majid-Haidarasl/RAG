"""Typed content of a TransferPackage (spec 10.3, 11.1, 11.2).

``TransferPackage.fields`` keeps the rendered text fields. ``TransferContent``
holds the same package as typed value objects, filled only from data the core
already has (no model writes any of it):

=================================  =============================================
spec 10.3 item                     source
=================================  =============================================
node identity and report phase     ``ReportIdentity`` (cycle, node, layer, target)
completed projects summary         ``ProjectSummary`` (Phase 12 project registry)
research per project               ``ProjectSummary.research``
achievements                       ``achievements`` (track records)
current issues and sub-issues      ``IssueProgress`` with ``subissues``
progress percent per issue         recorded progress, else the spec 14.1 estimate
challenges                         ``challenges`` (track records)
unresolved issues                  open item ids + unsolved-issue records
key research gaps                  ``GapNote`` (research-gap rules)
executor capability note           ``ExecutorNote`` (AR-EXE-023 capacity, leads)
RFP and proposal status            ``RfpStatus``
decisions needed from above        ``DecisionNote`` (reserved decisions, blocked)
source citations                   ``citations``
judge score and explanation        ``JudgeNote`` (after review)
=================================  =============================================

Unknown parts stay empty. Project, research, gap and RFP data reach the
builder as ``NodeTracking`` on ``NodeKnowledge`` (built by the transfer ACL);
an upper layer gets them through the packages of its children.

``to_dict`` / ``from_dict`` round-trip; ``from_dict`` ignores unknown keys and
fills missing ones with defaults. ``TransferContent.from_payload`` reads a
stored package payload; a payload saved before this content existed is
rebuilt from its ``items``, ``capacity``, ``citations`` and ``review``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from typing import Any, ClassVar

from rag_core.shared_kernel.errors import InvariantError

__all__ = [
    "DecisionNote",
    "ExecutorNote",
    "GapNote",
    "IssueProgress",
    "JudgeNote",
    "NodeTracking",
    "ProjectSummary",
    "ReportIdentity",
    "RfpStatus",
    "SubIssueProgress",
    "TrackNote",
    "TransferContent",
    "build_content",
    "decision_notes",
    "executor_note",
    "issue_progress",
]


def _plain(value: Any) -> Any:
    if isinstance(value, _Value):
        return value.to_dict()
    if isinstance(value, tuple | list):
        return [_plain(v) for v in value]
    return value


class _Value:
    """Mixin: dict round-trip with nested value objects."""

    _nested: ClassVar[dict[str, type[_Value]]] = {}

    def to_dict(self) -> dict[str, Any]:
        return {f.name: _plain(getattr(self, f.name)) for f in fields(self)}  # type: ignore[arg-type]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Any:
        if not isinstance(data, Mapping):
            raise InvariantError(f"{cls.__name__}: expected a mapping")
        kwargs: dict[str, Any] = {}
        for f in fields(cls):  # type: ignore[arg-type]
            if f.name not in data or data[f.name] is None:
                continue
            value = data[f.name]
            sub = cls._nested.get(f.name)
            if sub is not None:
                value = (
                    tuple(sub.from_dict(v) for v in value)
                    if isinstance(value, list | tuple)
                    else sub.from_dict(value)
                )
            elif isinstance(value, list):
                value = tuple(value)
            kwargs[f.name] = value
        try:
            return cls(**kwargs)
        except TypeError as exc:
            raise InvariantError(f"{cls.__name__}: {exc}") from exc


@dataclass(frozen=True)
class ReportIdentity(_Value):
    cycle_id: str = ""
    node_id: str = ""
    layer: int = 0
    target_node: str = ""
    target_layer: int = 0
    detail_level: str = ""
    node_name_en: str = ""
    node_name_fa: str = ""


@dataclass(frozen=True)
class TrackNote(_Value):
    """A research, achievement, challenge or unsolved-issue record (spec 11.1)."""

    record_id: str
    kind: str
    state: str
    title_en: str
    title_fa: str = ""
    project: str = ""
    issues: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProjectSummary(_Value):
    _nested: ClassVar[dict[str, type[_Value]]] = {"research": TrackNote}

    project_id: str
    name_en: str
    owner_node: str
    status: str
    progress_percent: int
    name_fa: str = ""
    issues: tuple[str, ...] = ()
    research: tuple[TrackNote, ...] = ()

    @property
    def completed(self) -> bool:
        return self.status == "completed"


@dataclass(frozen=True)
class SubIssueProgress(_Value):
    item_id: str
    title_en: str
    status: str
    title_fa: str = ""
    owner_node: str = ""


@dataclass(frozen=True)
class IssueProgress(_Value):
    _nested: ClassVar[dict[str, type[_Value]]] = {"subissues": SubIssueProgress}

    issue_id: str
    title_en: str
    status: str
    progress_percent: int | None = None
    progress_source: str = ""  # recorded | estimated | "" (unknown)
    title_fa: str = ""
    subissues: tuple[SubIssueProgress, ...] = ()


@dataclass(frozen=True)
class GapNote(_Value):
    gap_id: str
    kind: str
    severity: str
    subject: str
    title_en: str
    title_fa: str = ""
    issue_id: str = ""


@dataclass(frozen=True)
class ExecutorNote(_Value):
    executors: int = 0
    published: int = 0
    hours_per_week: int = 0
    unit_planning: tuple[str, ...] = ()
    leads: tuple[str, ...] = ()


@dataclass(frozen=True)
class RfpStatus(_Value):
    rfp_id: str
    status: str  # open (proposals not all scored) | evaluated
    owner_node: str = ""
    issues: tuple[str, ...] = ()
    proposals: tuple[str, ...] = ()
    selected: str = ""
    weighted: str = ""


@dataclass(frozen=True)
class DecisionNote(_Value):
    item_id: str
    title_en: str
    reason: str  # reserved_decision | blocked
    status: str = ""
    title_fa: str = ""
    decision_amount_mtoman: int | None = None


@dataclass(frozen=True)
class JudgeNote(_Value):
    judge: str
    language: str
    total: int
    out_of: int
    accepted: bool
    explanation: tuple[str, ...] = ()


def _unique(values: Iterable[Any], key: Callable[[Any], str]) -> tuple[Any, ...]:
    seen: dict[str, Any] = {}
    for value in values:
        seen.setdefault(key(value), value)
    return tuple(seen.values())


@dataclass(frozen=True)
class NodeTracking(_Value):
    """Project, research, gap and RFP data of one node (built by the transfer ACL)."""

    _nested: ClassVar[dict[str, type[_Value]]] = {
        "projects": ProjectSummary,
        "achievements": TrackNote,
        "challenges": TrackNote,
        "unsolved": TrackNote,
        "research_gaps": GapNote,
        "rfps": RfpStatus,
    }

    projects: tuple[ProjectSummary, ...] = ()
    achievements: tuple[TrackNote, ...] = ()
    challenges: tuple[TrackNote, ...] = ()
    unsolved: tuple[TrackNote, ...] = ()
    research_gaps: tuple[GapNote, ...] = ()
    rfps: tuple[RfpStatus, ...] = ()

    @property
    def empty(self) -> bool:
        return not any(
            (self.projects, self.achievements, self.challenges, self.unsolved,
             self.research_gaps, self.rfps)
        )

    def merge(self, other: NodeTracking) -> NodeTracking:
        """Own entries first; one copy per id."""
        return NodeTracking(
            projects=_unique([*self.projects, *other.projects], lambda p: p.project_id),
            achievements=_unique(
                [*self.achievements, *other.achievements], lambda r: r.record_id
            ),
            challenges=_unique([*self.challenges, *other.challenges], lambda r: r.record_id),
            unsolved=_unique([*self.unsolved, *other.unsolved], lambda r: r.record_id),
            research_gaps=_unique(
                [*self.research_gaps, *other.research_gaps], lambda g: g.gap_id
            ),
            rfps=_unique([*self.rfps, *other.rfps], lambda r: r.rfp_id),
        )


@dataclass(frozen=True)
class TransferContent(_Value):
    _nested: ClassVar[dict[str, type[_Value]]] = {
        "identity": ReportIdentity,
        "projects": ProjectSummary,
        "achievements": TrackNote,
        "challenges": TrackNote,
        "unsolved": TrackNote,
        "issues": IssueProgress,
        "research_gaps": GapNote,
        "executor_note": ExecutorNote,
        "rfps": RfpStatus,
        "decisions": DecisionNote,
        "judge": JudgeNote,
    }

    identity: ReportIdentity = ReportIdentity()
    projects: tuple[ProjectSummary, ...] = ()
    achievements: tuple[TrackNote, ...] = ()
    challenges: tuple[TrackNote, ...] = ()
    issues: tuple[IssueProgress, ...] = ()
    unresolved_issues: tuple[str, ...] = ()
    unsolved: tuple[TrackNote, ...] = ()
    research_gaps: tuple[GapNote, ...] = ()
    executor_note: ExecutorNote = ExecutorNote()
    rfps: tuple[RfpStatus, ...] = ()
    decisions: tuple[DecisionNote, ...] = ()
    citations: tuple[str, ...] = ()
    judge: tuple[JudgeNote, ...] = ()

    @property
    def completed_projects(self) -> tuple[ProjectSummary, ...]:
        return tuple(p for p in self.projects if p.completed)

    @property
    def tracking(self) -> NodeTracking:
        return NodeTracking(
            projects=self.projects,
            achievements=self.achievements,
            challenges=self.challenges,
            unsolved=self.unsolved,
            research_gaps=self.research_gaps,
            rfps=self.rfps,
        )

    def with_judge(self, verdicts: Sequence[Any]) -> TransferContent:
        """Copy with one ``JudgeNote`` per verdict (score plus reasons and notes)."""
        return replace(self, judge=tuple(_judge_note(v) for v in verdicts))

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> TransferContent:
        """Typed content of a stored package; older payloads are rebuilt from their keys."""
        stored = payload.get("content")
        if isinstance(stored, Mapping):
            return cls.from_dict(stored)
        return _legacy(payload)


def _get(obj: Any, name: str, default: Any) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _judge_note(verdict: Any) -> JudgeNote:
    reasons = _get(verdict, "reasons", ()) or ()
    notes = _get(verdict, "notes", ()) or ()
    return JudgeNote(
        judge=str(_get(verdict, "judge", "")),
        language=str(_get(verdict, "language", "")),
        total=int(_get(verdict, "total", 0)),
        out_of=int(_get(verdict, "out_of", 0)),
        accepted=bool(_get(verdict, "accepted", False)),
        explanation=tuple(str(x) for x in (*reasons, *notes)),
    )


def _legacy(payload: Mapping[str, Any]) -> TransferContent:
    from rag_core.transfer.domain.items import CapacitySummary, TransferItem

    identity = ReportIdentity(
        cycle_id=str(payload.get("cycle_id", "")),
        node_id=str(payload.get("source_node", "")),
        layer=int(payload.get("source_layer", 0) or 0),
        target_node=str(payload.get("target_node", "")),
        target_layer=int(payload.get("target_layer", 0) or 0),
        detail_level=str(payload.get("detail_level", "")),
    )
    items = [TransferItem.from_dict(i) for i in payload.get("items") or ()]
    capacity = CapacitySummary.from_dict(payload.get("capacity") or {})
    content = build_content(
        identity, items, capacity, [str(c) for c in payload.get("citations") or ()]
    )
    review = payload.get("review") or {}
    verdicts = [v for v in review.get("verdicts") or () if isinstance(v, Mapping)]
    return content.with_judge(verdicts)


# ---------------------------------------------------------------- builders


def issue_progress(items: Sequence[Any]) -> tuple[IssueProgress, ...]:
    """One entry per parent issue (first-seen order), its sub-issue items in order."""
    order: list[str] = []
    contexts: dict[str, Any] = {}
    subs: dict[str, list[SubIssueProgress]] = {}
    own: dict[str, Any] = {}
    for item in items:
        parent = item.parent_id
        if parent not in contexts:
            order.append(parent)
            contexts[parent] = item.issue
            subs[parent] = []
        if contexts[parent] is None and item.issue is not None:
            contexts[parent] = item.issue
        if item.is_subissue:
            subs[parent].append(
                SubIssueProgress(
                    item.item_id, item.title_en, item.status, item.title_fa, item.owner_node
                )
            )
        else:
            own[parent] = item
    out: list[IssueProgress] = []
    for parent in order:
        ctx = contexts[parent]
        item = own.get(parent)
        recorded = getattr(ctx, "progress", None)
        estimate = getattr(ctx, "progress_estimate", None)
        if recorded is not None:
            progress, source = int(recorded), "recorded"
        elif estimate is not None:
            progress, source = int(estimate), "estimated"
        else:
            progress, source = None, ""
        if ctx is not None:
            title_en, title_fa, status = ctx.title_en, ctx.title_fa, ctx.status
        else:
            title_en = item.title_en if item else parent
            title_fa = item.title_fa if item else ""
            status = ""
        if not status and item is not None:
            status = item.status
        out.append(
            IssueProgress(
                issue_id=parent,
                title_en=title_en,
                status=status,
                progress_percent=progress,
                progress_source=source,
                title_fa=title_fa,
                subissues=tuple(subs[parent]),
            )
        )
    return tuple(out)


def executor_note(capacity: Any, items: Sequence[Any]) -> ExecutorNote:
    return ExecutorNote(
        executors=capacity.executors,
        published=capacity.published,
        hours_per_week=capacity.hours_per_week,
        unit_planning=tuple(capacity.unit_planning),
        leads=tuple(dict.fromkeys(i.lead for i in items if i.lead)),
    )


def decision_notes(items: Sequence[Any]) -> tuple[DecisionNote, ...]:
    """Open items the upper layer must decide on: reserved decisions, then blocked."""
    out: list[DecisionNote] = []
    for item in items:
        if not item.is_open:
            continue
        if item.reserved_decision:
            reason = "reserved_decision"
        elif item.is_blocked:
            reason = "blocked"
        else:
            continue
        amount = item.issue.decision_amount_mtoman if item.issue is not None else None
        out.append(
            DecisionNote(item.item_id, item.title_en, reason, item.status, item.title_fa, amount)
        )
    return tuple(out)


def build_content(
    identity: ReportIdentity,
    items: Sequence[Any],
    capacity: Any,
    citations: Sequence[str],
    tracking: NodeTracking | None = None,
) -> TransferContent:
    tracking = tracking or NodeTracking()
    return TransferContent(
        identity=identity,
        projects=tracking.projects,
        achievements=tracking.achievements,
        challenges=tracking.challenges,
        issues=issue_progress(items),
        unresolved_issues=tuple(i.item_id for i in items if i.is_open),
        unsolved=tracking.unsolved,
        research_gaps=tracking.research_gaps,
        executor_note=executor_note(capacity, items),
        rfps=tracking.rfps,
        decisions=decision_notes(items),
        citations=tuple(citations),
    )
