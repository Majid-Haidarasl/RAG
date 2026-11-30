"""Spec 16.2 judge report fields and human-review marking."""

from pathlib import Path

import pytest

from rag_core.judging.application.services import LlmJudge
from rag_core.judging.domain.report import (
    ACTION_ADD_CITATIONS,
    ACTION_HUMAN_REVIEW,
    ACTION_LESS_DETAIL,
    ACTION_MORE_DETAIL,
    ACTION_REGENERATE,
    build_report,
)
from rag_core.judging.domain.rubric import default_rubric
from rag_core.judging.domain.rule_judge import RuleBasedJudge
from rag_core.judging.domain.threshold import AcceptancePolicy, Decision, PolicyOutcome
from rag_core.judging.infrastructure.prompt_yaml import load_judge_prompts
from rag_core.qa.domain.fact_check import CitedFactValidator
from tests.fixtures.judge.samples import FULL, qa_fa, reply
from tests.fixtures.rag.fakes import FakeChat

pytestmark = [pytest.mark.judging, pytest.mark.judge]

ROOT = Path(__file__).resolve().parents[3]
PROMPTS = load_judge_prompts(ROOT / "config" / "prompts" / "judge")
KEYS = {
    "score",
    "out_of",
    "accepted",
    "decision",
    "explanation",
    "missing_information",
    "unsupported_claims",
    "too_much_detail",
    "too_little_detail",
    "revision_suggestions",
    "needs_human_review",
    "actions",
}


def test_accepted_result_needs_no_review() -> None:
    result = LlmJudge(default_rubric(), PROMPTS, FakeChat(reply=reply())).judge(qa_fa())
    report = result.report
    assert report.accepted and report.score == 20 and report.out_of == 20
    assert not report.needs_human_review and report.actions == ()
    assert report.explanation == "accept 20/20"
    assert set(result.to_dict()["report"]) == KEYS
    assert result.needs_human_review is False


def test_below_threshold_llm_result_is_marked_for_review() -> None:
    scores = {**FULL, "completeness": 1, "citation": 2}
    raw = reply(scores, issues=["the answer omits the resolution time"])
    result = LlmJudge(default_rubric(), PROMPTS, FakeChat(reply=raw)).judge(qa_fa())
    report = result.report
    assert not report.accepted and report.needs_human_review and result.needs_human_review
    assert report.too_little_detail
    assert ACTION_MORE_DETAIL in report.actions and ACTION_ADD_CITATIONS in report.actions
    assert report.actions[-1] == ACTION_HUMAN_REVIEW
    assert "omits the resolution time" in report.explanation
    assert report.revision_suggestions


def test_error_result_asks_to_regenerate_and_review() -> None:
    result = LlmJudge(
        default_rubric(), PROMPTS, FakeChat(reply="not json"), retries=0
    ).judge(qa_fa())
    report = result.report
    assert report.decision == "error" and report.needs_human_review
    assert report.actions == (ACTION_REGENERATE, ACTION_HUMAN_REVIEW)


def test_rule_tags_map_to_spec_fields() -> None:
    policy = AcceptancePolicy(default_rubric())
    outcome = policy.decide({**FULL, "grounding": 1, "completeness": 1})
    report = build_report(
        outcome,
        (
            "unsupported:۹۹ درصد",
            "too_long",
            "items:1/3",
            "lead_missing:AR-ISS-050/HW",
            "no_citation",
            "language_unclear",
        ),
    )
    assert report.unsupported_claims == ("۹۹ درصد",)
    assert report.too_much_detail and report.too_little_detail
    assert "items 1/3 mentioned" in report.missing_information
    assert "lead executor for AR-ISS-050/HW" in report.missing_information
    assert report.actions == (
        ACTION_REGENERATE,
        ACTION_MORE_DETAIL,
        ACTION_LESS_DETAIL,
        ACTION_ADD_CITATIONS,
        ACTION_HUMAN_REVIEW,
    )
    # unknown rule tags are not copied into the explanation
    assert "language_unclear" not in report.explanation


def test_missing_criterion_is_missing_information() -> None:
    outcome = PolicyOutcome(Decision.REJECT, 15, 20, ("total 15<18", "missing:citation"))
    report = build_report(outcome)
    assert report.missing_information == ("criterion citation not scored",)
    assert report.explanation == "reject 15/20: total 15<18; missing:citation"


def test_rule_judge_reports_unsupported_claim() -> None:
    bad = qa_fa("برای حادثهٔ اولویت ۱ پاسخ باید ظرف ۹۹ دقیقه انجام شود [AR-SW-022 §4].")
    result = RuleBasedJudge(default_rubric(), CitedFactValidator()).judge(bad)
    report = result.report
    assert not report.accepted and report.needs_human_review
    assert report.unsupported_claims
    assert ACTION_REGENERATE in report.actions
