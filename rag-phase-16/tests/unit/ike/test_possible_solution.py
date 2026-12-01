"""Spec 12.5 possible answer / solution: assembly rules, service and Q&A ACL (fakes only)."""

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from rag_core.ike.application.services import IkeService
from rag_core.ike.application.solution import PossibleAnswerService
from rag_core.ike.domain.solution import (
    INSUFFICIENT_EN,
    GroundedAnswer,
    ResearchNeed,
    SolutionStatus,
    SolutionVerdict,
    StepAction,
)
from rag_core.ike.infrastructure.solution_acl import (
    QaAnswerAdapter,
    issue_statuses,
    research_needs,
)
from rag_core.judging.domain.rubric import default_rubric
from rag_core.judging.domain.rule_judge import RuleBasedJudge
from rag_core.qa.application.service import NodeScopedQaService, QaConfig
from rag_core.qa.domain.fact_check import CitedFactValidator
from rag_core.qa.infrastructure.prompt_yaml import load_qa_prompts
from rag_core.rag.application.indexing import build_retriever
from rag_core.rag.domain.context import ContextAssembler
from tests.fixtures.ike.samples import NAMES, sample_issue, sample_referrals
from tests.fixtures.rag.fakes import FakeChat, sample_records, sample_scope

pytestmark = [pytest.mark.ike, pytest.mark.ike_model]

QA_PROMPTS = load_qa_prompts(
    Path(__file__).resolve().parents[3] / "config" / "prompts" / "qa"
)
GOOD = GroundedAnswer(
    status="answered",
    text="Replace the RAID controller firmware first [AR-HW-012 §1].",
    citations=("AR-HW-012 §1",),
    grounded=True,
    confidence=0.71,
    verdict=SolutionVerdict("rule", 19, 20, True),
)


class FakeAnswers:
    def __init__(self, answer: GroundedAnswer | Exception) -> None:
        self.reply = answer
        self.calls: list[tuple[str, str]] = []

    def answer(self, question: str, node: str) -> GroundedAnswer:
        self.calls.append((question, node))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def _graph():
    return IkeService().build(sample_issue(), sample_referrals())


def _propose(answer, **kw):
    port = FakeAnswers(answer) if answer is not None else None
    return PossibleAnswerService(port).propose(sample_issue(), _graph(), names=NAMES, **kw), port


def test_grounded_answer_is_proposed_with_citations_and_judge() -> None:
    sol, port = _propose(GOOD)
    assert port.calls == [
        ("What is the documented solution for AR-ISS-050? Sample delivery delay", "N-LIB")
    ]
    assert sol.status is SolutionStatus.PROPOSED and sol.sufficient
    assert sol.direct_answer == GOOD.text and sol.citations == ("AR-HW-012 §1",)
    assert sol.confidence == 0.71 and sol.judge.total == 19
    assert sol.insufficient == {}
    data = sol.to_dict()
    assert data["status"] == "proposed" and data["judge"]["accepted"] is True


def test_solution_path_orders_blockers_first_with_rule_actions() -> None:
    sol, _ = _propose(GOOD)
    steps = {s.item_id: s for s in sol.solution_path}
    assert [s.item_id for s in sol.solution_path] == [
        "AR-ISS-050/HW",
        "AR-ISS-050/WIN",
        "AR-ISS-050/WEB",
    ]
    assert steps["AR-ISS-050/WIN"].action is StepAction.UNBLOCK
    assert steps["AR-ISS-050/WIN"].after == ("AR-ISS-050/HW",)
    assert steps["AR-ISS-050/WEB"].action is StepAction.DECISION
    assert steps["AR-ISS-050/HW"].lead == "EX-SAEED-AKBARI"
    codes = {(k.code, k.subject) for k in sol.known_limits}
    assert ("decision_reserved", "AR-ISS-050/WEB") in codes
    assert ("blocked", "AR-ISS-050/WIN") in codes


def test_executors_and_research_needs_come_from_the_graph() -> None:
    gap = ResearchNeed("AR-ISS-050", "GAP-RG-001", "research_gap", "research: open")
    sol, _ = _propose(GOOD, gaps=[gap])
    roles = {(e.item_id, e.executor_id, e.role) for e in sol.suggested_executors}
    assert ("AR-ISS-050/HW", "EX-SAEED-AKBARI", "lead") in roles
    assert ("AR-ISS-050/WEB", "EX-YASAMAN-KARAMI", "collaborator") in roles
    saeed = next(e for e in sol.suggested_executors if e.executor_id == "EX-SAEED-AKBARI")
    assert (saeed.name_en, saeed.name_fa) == NAMES["EX-SAEED-AKBARI"]
    lacks = [r for r in sol.research_needed if r.kind == "knowledge_lack"]
    assert len(lacks) == 4
    assert any(r.target == "AR-RFP-025" for r in lacks)
    assert sol.research_needed[-1] == gap


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (GroundedAnswer("insufficient_context"), "answer_insufficient_context"),
        (GroundedAnswer("out_of_scope", escalation="N-HW"), "answer_out_of_scope"),
        (replace(GOOD, grounded=False), "answer_not_grounded"),
        (replace(GOOD, citations=()), "answer_not_grounded"),
        (replace(GOOD, verdict=SolutionVerdict("rule", 12, 20, False)), "answer_rejected_by_judge"),
        (RuntimeError("down"), "answer_error:RuntimeError"),
        (None, "answer_not_requested"),
    ],
)
def test_without_a_usable_answer_knowledge_is_insufficient(answer, code) -> None:
    sol, _ = _propose(answer)
    assert sol.status is SolutionStatus.INSUFFICIENT_KNOWLEDGE and not sol.sufficient
    assert sol.direct_answer == "" and sol.citations == ()
    assert sol.insufficient["en"] == INSUFFICIENT_EN.format(issue="AR-ISS-050")
    assert "AR-ISS-050" in sol.insufficient["fa"]
    assert code in {k.code for k in sol.known_limits}
    # the record-based parts are still there
    assert len(sol.solution_path) == 3 and sol.suggested_executors


def test_out_of_scope_limit_names_the_node_to_ask() -> None:
    sol, _ = _propose(GroundedAnswer("out_of_scope", escalation="N-HW"))
    limit = next(k for k in sol.known_limits if k.code == "answer_out_of_scope")
    assert limit.detail == "ask N-HW"


def test_related_unresolved_and_closed_steps() -> None:
    issue = replace(
        sample_issue(),
        related_issues=("AR-ISS-024", "AR-ISS-034", "AR-ISS-999"),
        duplicate_of="AR-ISS-031",
    )
    hw, win, web = issue.sub_items
    issue = replace(issue, sub_items=(replace(hw, status="resolved"), win, web))
    graph = IkeService().build(issue, sample_referrals())
    sol = PossibleAnswerService(FakeAnswers(GOOD)).propose(
        issue,
        graph,
        question="q",
        issue_statuses={"AR-ISS-024": "in_progress", "AR-ISS-034": "closed", "AR-ISS-031": "triaged"},
    )
    assert sol.related_unresolved == ("AR-ISS-024", "AR-ISS-031")
    assert sol.question == "q"
    order = [s.item_id for s in sol.solution_path]
    assert order[-1] == "AR-ISS-050/HW" and sol.solution_path[-1].action is StepAction.DONE
    win_step = next(s for s in sol.solution_path if s.item_id == "AR-ISS-050/WIN")
    assert win_step.after == () and win_step.action is not StepAction.UNBLOCK
    assert all(e.item_id != "AR-ISS-050/HW" for e in sol.suggested_executors)


def test_persian_question() -> None:
    q = PossibleAnswerService.question_for(sample_issue(), "fa")
    assert q.startswith("راه‌حل مستند برای AR-ISS-050") and "تأخیر نمونه" in q


def _qa(reply: str) -> NodeScopedQaService:
    return NodeScopedQaService(
        build_retriever(sample_records(), scope=sample_scope()),
        ContextAssembler(),
        FakeChat(reply),
        QA_PROMPTS,
        config=QaConfig(evidence_min_lexical=2.0),
    )


def test_qa_adapter_copies_a_grounded_answer_and_judges_it() -> None:
    judge = RuleBasedJudge(default_rubric(), CitedFactValidator())
    adapter = QaAnswerAdapter(
        _qa("مرخصی ساعتی حداکثر ۴ ساعت در روز و ۱۶ ساعت در ماه است [AR-HR-005 §1]."),
        judge,
        sample_records(),
    )
    got = adapter.answer("سقف مرخصی ساعتی چقدر است؟", "N-HR")
    assert got.status == "answered" and got.grounded
    assert got.citations == ("AR-HR-005 §1",)
    assert got.verdict is not None and got.verdict.judge == "rule"
    assert got.verdict.out_of == 20 and 0 <= got.verdict.total <= 20
    assert adapter.last is not None and adapter.last.text == got.text


def test_qa_adapter_refusal_is_not_usable_and_not_judged() -> None:
    adapter = QaAnswerAdapter(_qa("INSUFFICIENT_CONTEXT"), RuleBasedJudge(default_rubric(), CitedFactValidator()))
    got = adapter.answer("سقف مرخصی ساعتی چقدر است؟", "N-HR")
    assert got.status == "insufficient_context" and not got.usable and got.verdict is None


def test_research_needs_and_statuses_helpers() -> None:
    gaps = [
        SimpleNamespace(gap_id="G1", issue_id="AR-ISS-050/WEB", kind=SimpleNamespace(value="knowledge"), title_en="Missing RFP"),
        SimpleNamespace(gap_id="G2", issue_id="AR-ISS-0500", kind="research", title_en="Other"),
    ]
    needs = research_needs(gaps, "AR-ISS-050")
    assert [(n.subject, n.target, n.note) for n in needs] == [
        ("AR-ISS-050/WEB", "G1", "knowledge: Missing RFP")
    ]
    issues = [SimpleNamespace(identifier="AR-ISS-1", status=SimpleNamespace(value="closed"))]
    assert issue_statuses(issues) == {"AR-ISS-1": "closed"}
