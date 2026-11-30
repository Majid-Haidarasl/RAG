"""Deterministic CaseJudge for RAG_API_MODEL_MODE=fake and API tests."""

from __future__ import annotations

from rag_core.judging.domain.cases import JudgeCase
from rag_core.judging.domain.results import JudgeResult
from rag_core.judging.domain.threshold import Decision, PolicyOutcome


class FakeCaseJudge:
    """Returns a fixed total; used in fake mode and injectable in tests."""

    name = "fake"

    def __init__(self, *, total: int = 20, out_of: int = 20, accept_total: int = 18) -> None:
        self.total = total
        self.out_of = out_of
        self.accept_total = accept_total
        self.calls: list[str] = []

    def judge(self, case: JudgeCase) -> JudgeResult:
        self.calls.append(case.case_id)
        decision = (
            Decision.ACCEPT if self.total >= self.accept_total else Decision.REJECT
        )
        outcome = PolicyOutcome(decision, self.total, self.out_of, ())
        return JudgeResult.for_case(case, self.name, {}, outcome)
