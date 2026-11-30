"""PromoteAnswer: judged QaAnswer → draft KnowledgeItem."""

from __future__ import annotations

from pathlib import Path

import pytest

from rag_core.judging.domain.cases import JudgeCase
from rag_core.judging.domain.results import JudgeResult
from rag_core.judging.domain.rubric import Criterion, Rubric
from rag_core.judging.domain.threshold import Decision, PolicyOutcome
from rag_core.judging.infrastructure.prompt_yaml import load_rubric
from rag_core.knowledge.domain.model import VersionStatus
from rag_core.knowledge.infrastructure.memory import InMemoryKnowledgeItemRepository
from rag_core.qa.application.promote import (
    PromoteAnswer,
    PromoteConfig,
    answer_source_id,
    document_id_for_answer,
)
from rag_core.qa.domain.citations import ParsedCitation, VerifiedCitation
from rag_core.qa.domain.errors import (
    AlreadyPromotedError,
    BelowJudgeThresholdError,
    NotGroundedError,
)
from rag_core.qa.domain.model import QaAnswer, QaStatus
from rag_core.qa.infrastructure.promote_factory import build_promote_answer
from rag_core.rag.infrastructure.config import QaSettings
from rag_core.shared_kernel.identifiers import DocumentId
from rag_core.shared_kernel.language import LanguageCode

ROOT = Path(__file__).resolve().parents[3]


def _grounded(text: str = "The contract is 2180 million toman [AR-HW-012].") -> QaAnswer:
    return QaAnswer(
        question="What is the contract value?",
        node="N-HW-REP",
        language="en",
        status=QaStatus.ANSWERED,
        text=text,
        citations=[
            VerifiedCitation(
                ParsedCitation("[AR-HW-012]", "AR-HW-012"), True, "document"
            )
        ],
        related=["AR-HW-012"],
    )


def _rubric(*, accept_total: int = 18, out_of: int = 20) -> Rubric:
    return Rubric(
        "test.rubric",
        "1.0.0",
        (
            Criterion("grounding", 5, 4, "G", "گ"),
            Criterion("correctness", 5, 4, "C", "د"),
            Criterion("citation", 4, 3, "Cit", "ا"),
            Criterion("completeness", 3, 2, "Comp", "ک"),
            Criterion("clarity", 3, 2, "Cl", "و"),
        ),
        out_of=out_of,
        accept_total=accept_total,
    )


class _FixedJudge:
    name = "fixed"

    def __init__(self, total: int, out_of: int = 20) -> None:
        self.total = total
        self.out_of = out_of

    def judge(self, case: JudgeCase) -> JudgeResult:
        decision = Decision.ACCEPT if self.total >= 18 else Decision.REJECT
        outcome = PolicyOutcome(decision, self.total, self.out_of, ())
        return JudgeResult.for_case(case, self.name, {}, outcome)


def test_promote_config_defaults_to_rubric_accept_total() -> None:
    rubric = _rubric(accept_total=18)
    cfg = PromoteConfig.from_rubric(rubric)
    assert cfg.min_judge_total == rubric.accept_total == 18
    override = PromoteConfig.from_rubric(rubric, override=19)
    assert override.min_judge_total == 19


def test_promote_rejects_ungrounded() -> None:
    repo = InMemoryKnowledgeItemRepository()
    svc = PromoteAnswer(repo, config=PromoteConfig.from_rubric(_rubric()))
    weak = QaAnswer("q", "N-CEO", "en", QaStatus.ANSWERED, "no citation", related=[])
    with pytest.raises(NotGroundedError):
        svc.promote(weak, judge_total=20)


def test_promote_rejects_below_threshold() -> None:
    repo = InMemoryKnowledgeItemRepository()
    svc = PromoteAnswer(repo, config=PromoteConfig.from_rubric(_rubric()))
    with pytest.raises(BelowJudgeThresholdError, match="17<18") as exc:
        svc.promote(_grounded(), judge_total=17)
    assert exc.value.judge_total == 17
    assert repo.find_by_document(DocumentId(document_id_for_answer(answer_source_id(_grounded())))) is None


def test_promote_threshold_from_config_override() -> None:
    repo = InMemoryKnowledgeItemRepository()
    cfg = PromoteConfig.from_rubric(_rubric(), override=19)
    svc = PromoteAnswer(repo, config=cfg)
    with pytest.raises(BelowJudgeThresholdError, match="18<19"):
        svc.promote(_grounded(), judge_total=18)


def test_promote_uses_loaded_rubric_not_hardcoded_default() -> None:
    """A rubric with accept_total=17 must drive the bar (not a hardcoded 18)."""
    repo = InMemoryKnowledgeItemRepository()
    rubric = _rubric(accept_total=17)
    svc = PromoteAnswer(repo, config=PromoteConfig.from_rubric(rubric))
    with pytest.raises(BelowJudgeThresholdError, match="16<17"):
        svc.promote(_grounded(), judge_total=16)
    out = svc.promote(_grounded(), judge_total=17)
    assert out.judge_total == 17


def test_promote_stages_draft_with_source_metadata() -> None:
    repo = InMemoryKnowledgeItemRepository()
    svc = PromoteAnswer(repo, config=PromoteConfig.from_rubric(_rubric()))
    answer = _grounded()
    out = svc.promote(answer, judge_total=18, subject_domain="qa_promoted")
    source_id = answer_source_id(answer)
    assert out.source_answer_id == source_id
    assert out.document_id == document_id_for_answer(source_id)
    item = repo.find_by_document(DocumentId(out.document_id))
    assert item is not None
    draft = item.draft_version(LanguageCode.EN)
    assert draft is not None
    assert draft.status is VersionStatus.DRAFT
    assert draft.change_reason == f"promoted from answer {source_id}"
    assert draft.metadata["source_answer_id"] == source_id
    assert draft.metadata["judge_total"] == 18
    assert "judge_total=18" in draft.diff_summary
    assert draft.chunks[0].text == answer.text


def test_promote_duplicate_is_idempotent() -> None:
    repo = InMemoryKnowledgeItemRepository()
    svc = PromoteAnswer(repo, config=PromoteConfig.from_rubric(_rubric()))
    answer = _grounded()
    first = svc.promote(answer, judge_total=18)
    with pytest.raises(AlreadyPromotedError) as exc:
        svc.promote(answer, judge_total=20)
    assert exc.value.document_id == first.document_id
    assert exc.value.version == first.version
    assert len(repo.all()) == 1


def test_promote_judged_uses_injected_judge() -> None:
    repo = InMemoryKnowledgeItemRepository()
    svc = PromoteAnswer(
        repo, config=PromoteConfig.from_rubric(_rubric()), judge=_FixedJudge(19)
    )
    out = svc.promote_judged(_grounded())
    assert out.judge_total == 19


def test_factory_loads_yaml_rubric() -> None:
    repo = InMemoryKnowledgeItemRepository()
    yaml_rubric = load_rubric(ROOT / "config" / "prompts" / "judge" / "rubric.yaml")
    svc = build_promote_answer(
        repo, repo_root=ROOT, qa_settings=QaSettings(promote_min_judge_total=None)
    )
    assert svc.config.min_judge_total == yaml_rubric.accept_total
    assert svc.config.out_of == yaml_rubric.out_of


def test_factory_applies_promote_min_override() -> None:
    repo = InMemoryKnowledgeItemRepository()
    svc = build_promote_answer(
        repo, repo_root=ROOT, qa_settings=QaSettings(promote_min_judge_total=19)
    )
    assert svc.config.min_judge_total == 19
