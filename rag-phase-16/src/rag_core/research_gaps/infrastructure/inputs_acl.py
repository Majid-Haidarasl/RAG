"""Anti-corruption layer: issues (Phase 7), IKE digest (Phase 9) and project tracking -> ``GapInputs``."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date

from rag_core.ike.domain.model import RelationType
from rag_core.ingestion.domain.catalog import lookup
from rag_core.issues.domain.model import Issue
from rag_core.knowledge.domain.model import KnowledgeItem
from rag_core.projects.domain.model import ProjectRegistry
from rag_core.research_gaps.domain.model import (
    ConfidenceView,
    ConflictView,
    DimensionView,
    GapInputs,
    GapThresholds,
    IssueStateView,
    JudgeScoreView,
    KnowledgeAgeView,
    RecordView,
    SubIssueView,
)
from rag_core.shared_kernel.language import LanguageCode

# item id -> (lead executor id or name, lacks targets)
IkeItems = Mapping[str, tuple[str, tuple[str, ...]]]


def ike_items(digest: object | None) -> dict[str, tuple[str, tuple[str, ...]]]:
    """Phase 9 ``IssueDigest`` -> {sub-issue id: (lead, unique lack targets)}."""
    out: dict[str, tuple[str, tuple[str, ...]]] = {}
    if digest is None:
        return out
    for it in getattr(digest, "items", ()):
        targets = tuple(dict.fromkeys(str(t) for t, _ in getattr(it, "lacks", ())))
        out[str(it.item_id)] = (str(it.lead or ""), targets)
    return out


def issue_views(issues: Iterable[Issue]) -> tuple[IssueStateView, ...]:
    return tuple(
        IssueStateView(str(i.identifier), i.status.value, i.title, i.title_fa)
        for i in issues
    )


def subissue_views(
    issues: Iterable[Issue], ike: IkeItems | None = None
) -> tuple[SubIssueView, ...]:
    ike = ike or {}
    out: list[SubIssueView] = []
    for issue in issues:
        parent = str(issue.identifier)
        for sub in sorted(issue.subissues, key=lambda s: s.position):
            item_id = str(sub.identifier)
            lead, lacks = ike.get(item_id, ("", ()))
            out.append(
                SubIssueView(
                    item_id=item_id,
                    issue_id=parent,
                    title_en=sub.title,
                    title_fa=sub.title_fa,
                    status=sub.status.value,
                    owner_node=str(sub.owner_node) if sub.owner_node else "",
                    executors=tuple(sub.executors),
                    lead=lead,
                    lacks=tuple(lacks),
                    depends_on=tuple(f"{parent}/{code}" for code in sub.depends_on),
                    documents=tuple(str(d) for d in sub.related_documents),
                )
            )
    return tuple(out)


def record_views(registry: ProjectRegistry) -> tuple[RecordView, ...]:
    return tuple(
        RecordView(
            r.record_id,
            r.kind.value,
            r.state.value,
            r.title_en,
            r.title_fa,
            r.issues,
            r.nodes,
            r.evidence,
            r.people,
            r.validated_result,
        )
        for r in registry.records
    )


def dimension_views(registry: ProjectRegistry) -> tuple[DimensionView, ...]:
    return tuple(
        DimensionView(
            d.dimension_id, d.name_en, d.name_fa, d.state.value, d.evidence, d.research
        )
        for d in registry.scorecard
    )


def _doc_links(
    issues: Iterable[Issue] | None,
) -> dict[str, tuple[str, tuple[str, ...]]]:
    """document_id -> (first issue_id, nodes) from sub-issue related documents."""
    out: dict[str, tuple[str, tuple[str, ...]]] = {}
    if issues is None:
        return out
    for issue in issues:
        parent = str(issue.identifier)
        for sub in issue.subissues:
            nodes = (str(sub.owner_node),) if sub.owner_node else ()
            for doc in sub.related_documents:
                key = str(doc)
                if key not in out:
                    out[key] = (parent, nodes)
    return out


def knowledge_age_views(
    items: Iterable[KnowledgeItem],
    *,
    as_of: date,
    issues: Iterable[Issue] | None = None,
) -> tuple[KnowledgeAgeView, ...]:
    """One view per document with an active version that has ``effective_from``.

    ``as_of`` is required (callers must pass config / an explicit date — never
    ``date.today()`` inside this helper).
    """
    links = _doc_links(issues)
    out: list[KnowledgeAgeView] = []
    for item in items:
        starts = [
            v.effective_from
            for lang in LanguageCode
            if (v := item.find_active(lang)) is not None and v.effective_from is not None
        ]
        if not starts:
            continue
        start = min(starts)
        age_days = (as_of - start).days
        if age_days < 0:
            continue
        doc_id = str(item.document_id)
        issue_id, nodes = links.get(doc_id, ("", ()))
        entry = lookup(doc_id)
        out.append(
            KnowledgeAgeView(
                document_id=doc_id,
                age_days=age_days,
                issue_id=issue_id,
                nodes=nodes,
                title_en=entry.title_en if entry else "",
                title_fa=entry.title_fa if entry else "",
            )
        )
    return tuple(out)


def conflict_views(graph: object | None) -> tuple[ConflictView, ...]:
    """Map IKE ``CONFLICTS`` relations to ``ConflictView`` (empty when none exist)."""
    if graph is None:
        return ()
    of_type = getattr(graph, "of_type", None)
    if of_type is None:
        return ()
    out: list[ConflictView] = []
    for rel in of_type(RelationType.CONFLICTS):
        source = str(rel.source_id)
        target = str(rel.target_id)
        subject = f"{source}|{target}"
        out.append(
            ConflictView(
                subject=subject,
                documents=(source, target),
                detail=str(getattr(rel, "source_note", "") or "sources conflict"),
            )
        )
    return tuple(out)


def judge_score_views(
    rows: Iterable[Mapping[str, object]] | Sequence[object],
) -> tuple[JudgeScoreView, ...]:
    """Plain judge result rows (``case_id``, ``total``, ``out_of``) -> views.

    Skips negative-control origins (``origin`` starting with ``negative:``).
    """
    out: list[JudgeScoreView] = []
    for row in rows:
        if isinstance(row, Mapping):
            data = row
        else:
            to_dict = getattr(row, "to_dict", None)
            data = to_dict() if callable(to_dict) else None
            if not isinstance(data, Mapping):
                continue
        origin = str(data.get("origin") or "")
        if origin.startswith("negative:"):
            continue
        case_id = str(data.get("case_id") or "").strip()
        if not case_id:
            continue
        total_raw = data.get("total")
        if total_raw is None:
            continue
        out_of_raw = data.get("out_of", 20)
        out.append(
            JudgeScoreView(
                subject=case_id,
                total=int(total_raw),
                out_of=int(out_of_raw) if out_of_raw is not None else 20,
            )
        )
    return tuple(out)


def confidence_views(
    rows: Iterable[Mapping[str, object]],
) -> tuple[ConfidenceView, ...]:
    """QA answer dicts with ``id`` / ``confidence`` -> views; null confidence skipped."""
    out: list[ConfidenceView] = []
    for row in rows:
        conf = row.get("confidence")
        if conf is None:
            continue
        subject = str(row.get("id") or "").strip()
        if not subject:
            question = str(row.get("question") or "").strip()
            node = str(row.get("node") or "").strip()
            subject = f"{node}:{question}" if question else ""
        if not subject:
            continue
        node = str(row.get("node") or "").strip()
        out.append(
            ConfidenceView(
                subject=subject,
                confidence=float(conf),
                nodes=(node,) if node else (),
            )
        )
    return tuple(out)


def build_inputs(
    registry: ProjectRegistry,
    issues: list[Issue],
    ike: IkeItems | None = None,
    as_of: date | None = None,
    *,
    thresholds: GapThresholds | None = None,
    knowledge_ages: Iterable[KnowledgeAgeView] | None = None,
    conflicts: Iterable[ConflictView] | None = None,
    judge_scores: Iterable[JudgeScoreView] | None = None,
    confidences: Iterable[ConfidenceView] | None = None,
) -> GapInputs:
    return GapInputs(
        records=record_views(registry),
        subissues=subissue_views(issues, ike),
        issues=issue_views(issues),
        scorecard=dimension_views(registry),
        knowledge_ages=tuple(knowledge_ages or ()),
        conflicts=tuple(conflicts or ()),
        judge_scores=tuple(judge_scores or ()),
        confidences=tuple(confidences or ()),
        thresholds=thresholds if thresholds is not None else GapThresholds(),
        as_of=as_of,
    )
