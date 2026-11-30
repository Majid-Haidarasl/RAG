"""Build the IKE graph of one issue from its views, referrals and comparisons.

Relations created (all checked against ``RELATION_RULES``):

===================  ==========================  =====================================================
type                 source → target             when
===================  ==========================  =====================================================
part_of              sub-issue → issue           every sub-issue
depends_on           sub-issue → sibling         every registry dependency
blocked_by           sub-issue → sibling         status blocked and depends_on non-empty
relates_to           issue → document            documents the issue cites (not its own file id)
relates_to           sub-issue → document        cited (1.0) or retrieved in scope but not cited
supports             document → issue/sub-issue  cited evidence (and comparison covered)
can_handle           executor → sub-issue        every recommended executor (confidence = match score)
executor_worked_on   executor → sub-issue        resolved registry named executors
evidence_for         document → executor         the executor holds a document the item cites
knowledge_lack       sub-issue → document        cited document no recommended executor holds
knowledge_lack       sub-issue → document        cited document outside the owner node's scope
knowledge_lack       sub-issue → gap:…           no lead executor / no in-scope evidence
similar_issue        issue → issue               similar_pairs at/above threshold; related/duplicate
conflicts            knowledge → knowledge       curated conflict_pairs
===================  ==========================  =====================================================

A cited document held only by executors of a sub-issue this one depends on
is still a lack, but with lower confidence and the note "covered through
dependency".
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace

from rag_core.ike.domain.comparison import IssueKnowledgeComparison
from rag_core.ike.domain.model import (
    IkeGraph,
    IkeRelation,
    RelationConfidence,
    RelationType,
)
from rag_core.ike.domain.views import IssueView, ReferralView, SubItemView
from rag_core.shared_kernel.identifiers import NodeIdentifier

GAP_NO_LEAD = "gap:no-lead-executor"
GAP_NO_EVIDENCE = "gap:no-in-scope-evidence"

NOTE_CITED = "cited by the issue registry"
NOTE_LACK_UNHELD = "no recommended executor holds this knowledge"
NOTE_LACK_DEPENDENCY = "covered through dependency on {dep}"
NOTE_LACK_SCOPE = "cited but outside the owner node's retrieval scope"
NOTE_SUPPORTS = "cited evidence"
NOTE_BLOCKED = "blocked awaiting dependency"
NOTE_WORKED_ON = "named in issue registry"
NOTE_RELATED = "registry related_issues"
NOTE_DUPLICATE = "registry duplicate_of"
NOTE_SIMILAR = "issue similarity score {score:.4f}"

DEFAULT_SIMILAR_ISSUE_MIN_SCORE = 0.25

# Provenance labels: which input produced a relation.
PROV_REGISTRY = "issue_registry"
PROV_SIMILARITY = "issue_similarity"
PROV_CONFLICTS = "conflict_pairs"
PROV_COMPARISON = "knowledge_comparison"
PROV_REFERRALS = "executor_referrals"
PROV_LACKS = "knowledge_lack_analysis"


def suggestion_confidence(rank: int) -> float:
    """Retrieved-but-not-cited documents: 0.7 at rank 1, minus 0.1 per rank, floor 0.3."""
    return round(max(0.3, 0.7 - 0.1 * (rank - 1)), 2)


def _rel(
    source: str, target: str, kind: RelationType, confidence: float, note: str
) -> IkeRelation:
    return IkeRelation(
        source,
        target,
        kind,
        RelationConfidence(round(min(1.0, max(0.0, confidence)), 4)),
        note,
    )


class IkeGraphBuilder:
    """Builds the graph; stamps every relation with provenance and, when a clock
    is injected, a ``created_at`` timestamp (no clock keeps output deterministic)."""

    def __init__(self, clock: Callable[[], str] | None = None) -> None:
        self.clock = clock

    def build(
        self,
        issue: IssueView,
        referrals: dict[str, list[ReferralView]],
        comparisons: dict[str, IssueKnowledgeComparison] | None = None,
        *,
        similar_pairs: Sequence[tuple[str, float]] | None = None,
        similar_issue_min_score: float = DEFAULT_SIMILAR_ISSUE_MIN_SCORE,
        conflict_pairs: Sequence[tuple[str, str, str]] | None = None,
    ) -> IkeGraph:
        comparisons = comparisons or {}
        graph = IkeGraph(NodeIdentifier(issue.owner_node))
        created_at = self.clock() if self.clock is not None else ""
        stamped = 0

        def stamp(provenance: str) -> None:
            nonlocal stamped
            for i in range(stamped, len(graph.relations)):
                r = graph.relations[i]
                graph.relations[i] = replace(
                    r,
                    created_at=r.created_at or created_at,
                    provenance=r.provenance or provenance,
                )
            stamped = len(graph.relations)

        for doc in dict.fromkeys(issue.related_documents):
            if doc != issue.issue_id:
                graph.add_if_absent(
                    _rel(issue.issue_id, doc, RelationType.RELATES_TO, 1.0, NOTE_CITED)
                )
                graph.add_if_absent(
                    _rel(doc, issue.issue_id, RelationType.SUPPORTS, 1.0, NOTE_SUPPORTS)
                )
        for sub in issue.sub_items:
            graph.add_checked(
                _rel(
                    sub.item_id,
                    issue.issue_id,
                    RelationType.PART_OF,
                    1.0,
                    "sub-issue of",
                )
            )
        for sub in issue.sub_items:
            for code in sub.depends_on:
                target = f"{sub.parent_id}/{code}"
                graph.add_checked(
                    _rel(
                        sub.item_id,
                        target,
                        RelationType.DEPENDS_ON,
                        1.0,
                        "registry dependency",
                    )
                )
                if sub.status == "blocked":
                    graph.add_if_absent(
                        _rel(
                            sub.item_id,
                            target,
                            RelationType.BLOCKED_BY,
                            1.0,
                            NOTE_BLOCKED,
                        )
                    )
        stamp(PROV_REGISTRY)
        self._similar(graph, issue, similar_pairs, similar_issue_min_score)
        stamp(PROV_SIMILARITY)
        for source, target, note in conflict_pairs or ():
            graph.add_if_absent(
                _rel(source, target, RelationType.CONFLICTS, 1.0, note)
            )
        stamp(PROV_CONFLICTS)
        for sub in issue.sub_items:
            self._knowledge(graph, sub, comparisons.get(sub.item_id))
            self._supports(graph, sub, comparisons.get(sub.item_id))
            stamp(PROV_COMPARISON)
            self._executors(graph, sub, referrals.get(sub.item_id, []))
            stamp(PROV_REFERRALS)
            self._worked_on(graph, sub)
            stamp(PROV_REGISTRY)
        for sub in issue.sub_items:
            self._lacks(graph, issue, sub, referrals, comparisons.get(sub.item_id))
        stamp(PROV_LACKS)
        return graph

    def _similar(
        self,
        graph: IkeGraph,
        issue: IssueView,
        similar_pairs: Sequence[tuple[str, float]] | None,
        min_score: float,
    ) -> None:
        scored: dict[str, tuple[float, str]] = {}

        def _offer(peer: str, score: float, note: str) -> None:
            if not peer or peer == issue.issue_id or score < min_score:
                return
            prev = scored.get(peer)
            if prev is None or score > prev[0]:
                scored[peer] = (score, note)

        for peer in issue.related_issues:
            _offer(peer, 1.0, NOTE_RELATED)
        if issue.duplicate_of:
            _offer(issue.duplicate_of, 1.0, NOTE_DUPLICATE)
        for peer, score in similar_pairs or ():
            _offer(peer, float(score), NOTE_SIMILAR.format(score=float(score)))
        for peer, (score, note) in scored.items():
            graph.add_if_absent(
                _rel(issue.issue_id, peer, RelationType.SIMILAR_ISSUE, score, note)
            )

    def _supports(
        self,
        graph: IkeGraph,
        sub: SubItemView,
        comparison: IssueKnowledgeComparison | None,
    ) -> None:
        docs = list(dict.fromkeys(sub.related_documents))
        if comparison is not None:
            for doc in comparison.covered:
                if doc not in docs:
                    docs.append(doc)
        for doc in docs:
            graph.add_if_absent(
                _rel(doc, sub.item_id, RelationType.SUPPORTS, 1.0, NOTE_SUPPORTS)
            )

    def _worked_on(self, graph: IkeGraph, sub: SubItemView) -> None:
        for executor_id in dict.fromkeys(sub.executor_ids):
            graph.add_if_absent(
                _rel(
                    executor_id,
                    sub.item_id,
                    RelationType.EXECUTOR_WORKED_ON,
                    1.0,
                    NOTE_WORKED_ON,
                )
            )

    def _knowledge(
        self,
        graph: IkeGraph,
        sub: SubItemView,
        comparison: IssueKnowledgeComparison | None,
    ) -> None:
        for doc in dict.fromkeys(sub.related_documents):
            note = NOTE_CITED
            if comparison is not None:
                rank = comparison.rank_of(doc)
                note += (
                    f"; retrieved rank {rank}" if rank else "; not retrieved in scope"
                )
            graph.add_if_absent(
                _rel(sub.item_id, doc, RelationType.RELATES_TO, 1.0, note)
            )
        if comparison is None:
            return
        for doc in comparison.suggested:
            rank = comparison.rank_of(doc) or len(comparison.retrieved)
            graph.add_if_absent(
                _rel(
                    sub.item_id,
                    doc,
                    RelationType.RELATES_TO,
                    suggestion_confidence(rank),
                    f"retrieved in scope rank {rank}, not cited ({comparison.mode})",
                )
            )

    def _executors(
        self, graph: IkeGraph, sub: SubItemView, refs: list[ReferralView]
    ) -> None:
        cited = set(sub.related_documents)
        for ref in refs:
            graph.add_if_absent(
                _rel(
                    ref.executor_id,
                    sub.item_id,
                    RelationType.CAN_HANDLE,
                    ref.score,
                    f"{ref.role} (match score {ref.score:.3f})",
                )
            )
            for doc in ref.knowledge_documents:
                if doc in cited:
                    graph.add_if_absent(
                        _rel(
                            doc,
                            ref.executor_id,
                            RelationType.EVIDENCE_FOR,
                            1.0,
                            "authoritative knowledge in the executor profile (AR-EXE-023)",
                        )
                    )

    def _lacks(
        self,
        graph: IkeGraph,
        issue: IssueView,
        sub: SubItemView,
        referrals: dict[str, list[ReferralView]],
        comparison: IssueKnowledgeComparison | None,
    ) -> None:
        refs = referrals.get(sub.item_id, [])
        held = {d for r in refs for d in r.knowledge_documents}
        for doc in dict.fromkeys(sub.related_documents):
            if doc in held:
                continue
            via = None
            for code in sub.depends_on:
                dep_id = f"{sub.parent_id}/{code}"
                if any(doc in r.knowledge_documents for r in referrals.get(dep_id, [])):
                    via = dep_id
                    break
            if via is not None:
                graph.add_if_absent(
                    _rel(
                        sub.item_id,
                        doc,
                        RelationType.KNOWLEDGE_LACK,
                        0.4,
                        NOTE_LACK_DEPENDENCY.format(dep=via),
                    )
                )
            else:
                graph.add_if_absent(
                    _rel(
                        sub.item_id,
                        doc,
                        RelationType.KNOWLEDGE_LACK,
                        0.8,
                        NOTE_LACK_UNHELD,
                    )
                )
        if not any(r.role == "lead" for r in refs):
            graph.add_if_absent(
                _rel(
                    sub.item_id,
                    GAP_NO_LEAD,
                    RelationType.KNOWLEDGE_LACK,
                    0.9,
                    "no lead executor in the owner node matches the item",
                )
            )
        if comparison is not None:
            for doc in comparison.outside_scope:
                graph.add_if_absent(
                    _rel(
                        sub.item_id,
                        doc,
                        RelationType.KNOWLEDGE_LACK,
                        0.6,
                        NOTE_LACK_SCOPE,
                    )
                )
            if not comparison.evidence:
                graph.add_if_absent(
                    _rel(
                        sub.item_id,
                        GAP_NO_EVIDENCE,
                        RelationType.KNOWLEDGE_LACK,
                        0.7,
                        f"no in-scope evidence above the floor ({comparison.mode})",
                    )
                )
