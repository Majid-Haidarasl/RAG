"""Build plain SIMILAR_ISSUE candidate pairs from the issue registry + comparator.

IKE domain stays free of issues imports; this ACL produces ``(peer_id, score)``
tuples for ``IkeGraphBuilder``.
"""

from __future__ import annotations

from rag_core.issues.domain.comparison import ComparisonConfig, IssueComparator
from rag_core.issues.domain.model import Issue
from rag_core.issues.domain.ports import TextEmbedder

SimilarPair = tuple[str, float]  # peer_id, score


def similar_issue_pairs(
    case: Issue,
    peers: list[Issue],
    *,
    min_score: float,
    embedder: TextEmbedder | None = None,
) -> list[SimilarPair]:
    """Explicit registry links (score 1.0) plus comparator peers at/above ``min_score``.

    Includes reverse ``related_issues`` / ``duplicate_of`` pointing at the case.
    Comparator runs with ``related_score=min_score`` so text (and optional embedding)
    similarity drives scores; pairs below the threshold are dropped.
    """
    case_id = str(case.identifier)
    scores: dict[str, float] = {}

    def _keep(peer_id: str, score: float) -> None:
        if peer_id == case_id or not peer_id:
            return
        if score < min_score:
            return
        prev = scores.get(peer_id)
        if prev is None or score > prev:
            scores[peer_id] = score

    for rel in case.related_issues:
        _keep(str(rel), 1.0)
    if case.duplicate_of is not None:
        _keep(str(case.duplicate_of), 1.0)

    for other in peers:
        oid = str(other.identifier)
        if oid == case_id:
            continue
        if case.identifier in other.related_issues:
            _keep(oid, 1.0)
        if other.duplicate_of is not None and str(other.duplicate_of) == case_id:
            _keep(oid, 1.0)

    comparator = IssueComparator(
        ComparisonConfig(related_score=min_score, include_subissues=False),
        embedder=embedder,
    )
    result = comparator.compare(case, [p for p in peers if str(p.identifier) != case_id])
    for cand in result.candidates:
        # Prefer issue-level keys; skip sub-issue profile keys.
        if "/" in cand.key:
            continue
        _keep(cand.key, float(cand.score))

    return sorted(scores.items(), key=lambda p: (-p[1], p[0]))
