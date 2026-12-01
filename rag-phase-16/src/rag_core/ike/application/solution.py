"""Spec 12.5 use case: propose a possible answer / solution for one issue."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from rag_core.ike.domain.model import IkeGraph
from rag_core.ike.domain.ports import GroundedAnswerPort
from rag_core.ike.domain.solution import (
    GroundedAnswer,
    PossibleSolution,
    ResearchNeed,
    assemble_solution,
)
from rag_core.ike.domain.summary import digest
from rag_core.ike.domain.views import IssueView

__all__ = ["PossibleAnswerService"]


class PossibleAnswerService:
    """Grounded Q&A for the direct answer, the IKE graph for everything else.

    Without an answer port (or when the port fails) the result is the
    insufficient-knowledge form with the solution path, research needs,
    executors, limits and related issues still filled in.
    """

    def __init__(self, answers: GroundedAnswerPort | None = None) -> None:
        self.answers = answers

    @staticmethod
    def question_for(issue: IssueView, language: str = "en") -> str:
        title = issue.title_fa if language == "fa" and issue.title_fa else issue.title
        if language == "fa":
            return f"راه‌حل مستند برای {issue.issue_id} چیست؟ {title}"
        return f"What is the documented solution for {issue.issue_id}? {title}"

    def propose(
        self,
        issue: IssueView,
        graph: IkeGraph,
        *,
        question: str | None = None,
        language: str = "en",
        names: Mapping[str, tuple[str, str]] | None = None,
        gaps: Iterable[ResearchNeed] = (),
        issue_statuses: Mapping[str, str] | None = None,
    ) -> PossibleSolution:
        q = question or self.question_for(issue, language)
        answer: GroundedAnswer | None = None
        if self.answers is not None:
            try:
                answer = self.answers.answer(q, issue.owner_node)
            except Exception as exc:  # noqa: BLE001 - reported as a known limit
                answer = GroundedAnswer(status=f"error:{type(exc).__name__}")
        return assemble_solution(
            digest(issue, graph),
            q,
            answer,
            names=names,
            gaps=gaps,
            issue_statuses=issue_statuses,
        )
