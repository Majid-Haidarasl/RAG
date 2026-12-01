"""Anti-corruption layer for the spec 12.5 possible-answer service.

* ``QaAnswerAdapter`` — ``GroundedAnswerPort`` over the Phase 8
  ``NodeScopedQaService``: the answer text, verified citation labels,
  confidence and escalation are copied; "grounded" means verified citations
  and every fact supported. With a Phase 10 ``CaseJudge`` the answer is judged
  as a Q&A case (``judge_case_from_answer``) with the cited chunk texts as
  sources.
* ``research_needs`` — research-gap results of one issue → ``ResearchNeed``.
* ``issue_statuses`` — issue id → status value, for the related-unresolved list.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Protocol

from rag_core.ike.domain.solution import GroundedAnswer, ResearchNeed, SolutionVerdict
from rag_core.judging.domain.cases import SourceBlock
from rag_core.judging.domain.ports import CaseJudge
from rag_core.qa.application.promote import judge_case_from_answer
from rag_core.qa.domain.model import QaAnswer, QaRequest, QaStatus
from rag_core.rag.domain.records import ChunkRecord

__all__ = ["QaAnswerAdapter", "issue_statuses", "research_needs"]


class _Asks(Protocol):
    def ask(self, request: QaRequest) -> QaAnswer: ...


class QaAnswerAdapter:
    def __init__(
        self,
        qa: _Asks,
        judge: CaseJudge | None = None,
        records: Iterable[ChunkRecord] = (),
    ) -> None:
        self.qa = qa
        self.judge = judge
        self.texts: dict[tuple[str, str, int], str] = {}
        for r in records:
            if r.is_active:
                self.texts.setdefault((r.document_id, r.language, int(r.order)), r.text)
        self.last: QaAnswer | None = None

    def _sources(self, answer: QaAnswer) -> tuple[SourceBlock, ...]:
        return tuple(
            SourceBlock(
                label=c.label,
                text=self.texts.get((c.document_id, c.language, int(c.order)), ""),
                document_id=c.document_id,
                order=c.order,
                language=c.language,
            )
            for c in answer.used_chunks
        )

    def answer(self, question: str, node: str) -> GroundedAnswer:
        qa = self.qa.ask(QaRequest(question, node))
        self.last = qa
        verdict: SolutionVerdict | None = None
        if self.judge is not None and qa.status is QaStatus.ANSWERED:
            result = self.judge.judge(judge_case_from_answer(qa, sources=self._sources(qa)))
            verdict = SolutionVerdict(
                judge=result.judge,
                total=result.total,
                out_of=result.outcome.out_of,
                accepted=result.accepted,
                reasons=tuple(result.outcome.reasons),
            )
        escalation = ""
        if qa.escalation is not None and qa.escalation.action == "escalate":
            escalation = qa.escalation.target
        return GroundedAnswer(
            status=qa.status.value,
            text=qa.text,
            citations=tuple(dict.fromkeys(c.citation.label for c in qa.valid_citations)),
            grounded=qa.grounded and qa.fact_check.all_supported,
            confidence=qa.confidence,
            escalation=escalation,
            verdict=verdict,
        )


def research_needs(gaps: Iterable[Any], issue_id: str) -> tuple[ResearchNeed, ...]:
    """Research-gap ``Gap`` objects of ``issue_id`` (or its sub-issues)."""
    out: list[ResearchNeed] = []
    for g in gaps:
        subject = str(getattr(g, "issue_id", "") or "")
        if subject != issue_id and not subject.startswith(f"{issue_id}/"):
            continue
        kind = getattr(g, "kind", "")
        out.append(
            ResearchNeed(
                subject=subject,
                target=str(g.gap_id),
                kind="research_gap",
                note=f"{getattr(kind, 'value', kind)}: {g.title_en}",
            )
        )
    return tuple(out)


def issue_statuses(issues: Iterable[Any]) -> Mapping[str, str]:
    return {str(i.identifier): getattr(i.status, "value", str(i.status)) for i in issues}
