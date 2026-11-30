"""Live judges attach the Phase 3 JudgeEvaluation (JudgeRubric + JudgeScore + Verdict)."""

from pathlib import Path

import pytest

from rag_core.judging.application.services import LlmJudge
from rag_core.judging.domain.model import JudgeEvaluation, JudgeRubric, Verdict
from rag_core.judging.domain.rubric import default_rubric
from rag_core.judging.domain.rule_judge import RuleBasedJudge
from rag_core.judging.infrastructure.prompt_yaml import load_judge_prompts
from rag_core.qa.domain.fact_check import CitedFactValidator
from tests.fixtures.judge.samples import FULL, qa_fa, reply
from tests.fixtures.rag.fakes import FakeChat

pytestmark = [pytest.mark.judging, pytest.mark.judge]

ROOT = Path(__file__).resolve().parents[3]
PROMPTS = load_judge_prompts(ROOT / "config" / "prompts" / "judge")


def test_rubric_exposes_phase3_judge_rubric() -> None:
    rubric = default_rubric()
    jr = rubric.judge_rubric
    assert isinstance(jr, JudgeRubric)
    assert jr.name == rubric.label and jr.threshold == rubric.threshold


def test_llm_judge_accept_carries_pass_evaluation() -> None:
    result = LlmJudge(default_rubric(), PROMPTS, FakeChat(reply=reply())).judge(qa_fa())
    ev = result.evaluation
    assert isinstance(ev, JudgeEvaluation)
    assert ev.verdict is Verdict.PASS and ev.score.value == result.total == 20
    assert ev.rubric == default_rubric().judge_rubric and ev.events == []
    assert ev.raw_output == result.raw


def test_llm_judge_criterion_minimum_fail_is_fail_verdict() -> None:
    # total 18 but grounding below its minimum: the policy rejects, so the verdict is FAIL
    scores = {**FULL, "grounding": 3}  # 3 + 5 + 4 + 3 + 3 = 18, grounding 3 < 4
    result = LlmJudge(default_rubric(), PROMPTS, FakeChat(reply=reply(scores))).judge(
        qa_fa()
    )
    assert not result.accepted
    ev = result.evaluation
    assert ev is not None and ev.verdict is Verdict.FAIL
    assert ev.events and ev.events[0].name == "JudgeScoreBelowThreshold"
    assert ev.events[0].payload["reasons"] == list(result.outcome.reasons)


def test_unparseable_reply_has_no_evaluation() -> None:
    result = LlmJudge(
        default_rubric(), PROMPTS, FakeChat(reply="not json"), retries=0
    ).judge(qa_fa())
    assert result.decision.value == "error" and result.evaluation is None


def test_rule_judge_carries_evaluation() -> None:
    result = RuleBasedJudge(default_rubric(), CitedFactValidator()).judge(qa_fa())
    ev = result.evaluation
    assert ev is not None
    assert (ev.verdict is Verdict.PASS) == result.accepted
    assert ev.score.value == result.total
