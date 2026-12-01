"""Transfer ACL: project, research, gap and RFP data for each node (spec 10.3).

Builds the ``NodeTracking`` value object that the package builder copies into
``TransferContent``. It reads other contexts' domain objects only:

* Phase 12 ``ProjectRegistry`` — projects owned by the node, their research
  records, and achievement / challenge / unsolved-issue records naming the
  node (or attached to a project it owns);
* research-gap ``Gap`` results — gaps naming the node;
* ``Rfp`` aggregates — RFPs owned by the node, with vendor names and whether
  every proposal has a weighted score.

Nothing is written or summarised here; titles and states are copied as stored.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace

from rag_core.projects.domain.model import ProjectRegistry, RecordKind, TrackRecord
from rag_core.research_gaps.domain.model import Gap
from rag_core.rfp.domain.model import Rfp
from rag_core.transfer.domain.content import (
    GapNote,
    NodeTracking,
    ProjectSummary,
    RfpStatus,
    TrackNote,
)
from rag_core.transfer.domain.items import NodeKnowledge

__all__ = ["build_tracking", "node_tracking", "rfp_status", "with_tracking"]


def _note(record: TrackRecord) -> TrackNote:
    return TrackNote(
        record_id=record.record_id,
        kind=record.kind.value,
        state=record.state.value,
        title_en=record.title_en,
        title_fa=record.title_fa,
        project=record.project,
        issues=tuple(record.issues),
    )


def rfp_status(rfp: Rfp, issues: Iterable[str] = ()) -> RfpStatus:
    proposals = list(rfp.proposals)
    scored = bool(proposals) and all(p.weighted is not None for p in proposals)
    return RfpStatus(
        rfp_id=str(rfp.identifier),
        status="evaluated" if scored else "open",
        owner_node=str(rfp.owning_node),
        issues=tuple(issues),
        proposals=tuple(p.vendor for p in proposals),
    )


def node_tracking(
    node_id: str,
    registry: ProjectRegistry | None = None,
    gaps: Iterable[Gap] = (),
    rfps: Iterable[RfpStatus] = (),
) -> NodeTracking:
    projects: list[ProjectSummary] = []
    owned: set[str] = set()
    records: dict[RecordKind, list[TrackNote]] = {k: [] for k in RecordKind}
    if registry is not None:
        for project in registry.projects:
            if project.owner_node != node_id:
                continue
            owned.add(project.project_id)
            projects.append(
                ProjectSummary(
                    project_id=project.project_id,
                    name_en=project.name_en,
                    owner_node=project.owner_node,
                    status=project.status.value,
                    progress_percent=project.progress_percent,
                    name_fa=project.name_fa,
                    issues=tuple(project.issues),
                    research=tuple(
                        _note(r)
                        for r in registry.records_of(RecordKind.RESEARCH, project.project_id)
                    ),
                )
            )
        for record in registry.records:
            if record.kind is RecordKind.RESEARCH:
                continue
            if node_id in record.nodes or (record.project and record.project in owned):
                records[record.kind].append(_note(record))
    return NodeTracking(
        projects=tuple(projects),
        achievements=tuple(records[RecordKind.ACHIEVEMENT]),
        challenges=tuple(records[RecordKind.CHALLENGE]),
        unsolved=tuple(records[RecordKind.UNSOLVED_ISSUE]),
        research_gaps=tuple(
            GapNote(
                gap_id=g.gap_id,
                kind=g.kind.value,
                severity=g.severity.value,
                subject=g.subject,
                title_en=g.title_en,
                title_fa=g.title_fa,
                issue_id=g.issue_id,
            )
            for g in gaps
            if node_id in g.nodes
        ),
        rfps=tuple(r for r in rfps if r.owner_node == node_id),
    )


def build_tracking(
    node_ids: Iterable[str],
    registry: ProjectRegistry | None = None,
    gaps: Iterable[Gap] = (),
    rfps: Iterable[RfpStatus] = (),
) -> dict[str, NodeTracking]:
    gap_list, rfp_list = list(gaps), list(rfps)
    return {n: node_tracking(n, registry, gap_list, rfp_list) for n in node_ids}


def with_tracking(
    knowledge: Mapping[str, NodeKnowledge], tracking: Mapping[str, NodeTracking]
) -> dict[str, NodeKnowledge]:
    """Copy of ``knowledge`` with each node's tracking attached (empty ones skipped)."""
    out: dict[str, NodeKnowledge] = {}
    for node_id, node in knowledge.items():
        extra = tracking.get(node_id)
        out[node_id] = replace(node, tracking=extra) if extra and not extra.empty else node
    return out
