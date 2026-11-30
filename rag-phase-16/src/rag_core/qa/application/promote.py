"""Promote a judged QaAnswer into a reviewed (draft) KnowledgeItem."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256

from rag_core.judging.domain.cases import Expectation, JudgeCase, SourceBlock
from rag_core.judging.domain.ports import CaseJudge
from rag_core.judging.domain.rubric import OutputKind, Rubric
from rag_core.knowledge.domain.model import (
    KnowledgeChunk,
    KnowledgeItem,
    KnowledgeScope,
    VersionTag,
)
from rag_core.knowledge.domain.repositories import KnowledgeItemRepository
from rag_core.qa.domain.errors import (
    AlreadyPromotedError,
    BelowJudgeThresholdError,
    NotGroundedError,
)
from rag_core.qa.domain.model import QaAnswer, QaStatus
from rag_core.shared_kernel.confidentiality import Confidentiality
from rag_core.shared_kernel.errors import InvariantError
from rag_core.shared_kernel.events import DomainEvent
from rag_core.shared_kernel.identifiers import (
    DocumentId,
    KnowledgeItemId,
    NodeIdentifier,
)
from rag_core.shared_kernel.language import LanguageCode


@dataclass(frozen=True)
class PromoteConfig:
    """``min_judge_total`` comes from the judge rubric ``accept_total`` (or an override)."""

    min_judge_total: int
    out_of: int

    @classmethod
    def from_rubric(cls, rubric: Rubric, *, override: int | None = None) -> PromoteConfig:
        total = rubric.accept_total if override is None else override
        if not 1 <= total <= rubric.out_of:
            raise InvariantError(
                f"promote_min_judge_total must be within 1..{rubric.out_of}, got {total}"
            )
        return cls(min_judge_total=total, out_of=rubric.out_of)


@dataclass(frozen=True)
class PromoteResult:
    document_id: str
    version: str
    source_answer_id: str
    judge_total: int

    def to_dict(self) -> dict[str, object]:
        return {
            "document_id": self.document_id,
            "version": self.version,
            "source_answer_id": self.source_answer_id,
            "judge_total": self.judge_total,
        }


def answer_source_id(answer: QaAnswer) -> str:
    digest = sha256(
        f"{answer.node}\n{answer.question}\n{answer.text}".encode()
    ).hexdigest()
    return f"qa:{digest[:16]}"


def document_id_for_answer(source_id: str) -> str:
    """Stable ``DocumentId`` derived from ``qa:<hex>`` provenance."""
    hexpart = source_id.removeprefix("qa:")
    if len(hexpart) < 8:
        raise InvariantError(f"invalid source_answer_id: {source_id!r}")
    a = int(hexpart[0:4], 16) % 10000
    b = int(hexpart[4:8], 16) % 10000
    return f"AR-ANS-{a:04d}-{b:04d}"


def judge_case_from_answer(
    answer: QaAnswer,
    *,
    sources: tuple[SourceBlock, ...] = (),
) -> JudgeCase:
    """Build a ``JudgeCase`` for promoting a live Q&A answer."""
    if answer.status is QaStatus.ANSWERED:
        kind = OutputKind.QA_ANSWER
        expected = "answered"
    else:
        kind = OutputKind.QA_REFUSAL
        expected = answer.status.value
    blocks = sources
    if not blocks and answer.used_chunks:
        blocks = tuple(
            SourceBlock(
                label=chunk.label,
                text="",
                document_id=chunk.document_id,
                order=chunk.order,
                language=chunk.language,
            )
            for chunk in answer.used_chunks
        )
    escalation = ""
    if answer.escalation is not None and answer.escalation.action == "escalate":
        escalation = answer.escalation.target
    return JudgeCase(
        case_id=answer_source_id(answer),
        kind=kind,
        language=answer.language if answer.language in {"fa", "en"} else "en",
        task=answer.question,
        output=answer.text,
        sources=blocks,
        expectation=Expectation(status=expected),
        status=answer.status.value,
        escalation=escalation,
        node=answer.node,
        origin="promote",
    )


def _chunk_answer(answer: QaAnswer, document_id: str) -> list[KnowledgeChunk]:
    text = answer.text.strip()
    if not text:
        raise InvariantError("cannot promote an empty answer")
    return [
        KnowledgeChunk(
            chunk_id=f"{document_id}#c0001",
            order=1,
            text=text,
            heading_path="promoted_answer",
            section="answer",
        )
    ]


class PromoteAnswer:
    """Turn a grounded, judge-accepted QaAnswer into a draft KnowledgeItem."""

    def __init__(
        self,
        repository: KnowledgeItemRepository,
        *,
        config: PromoteConfig,
        judge: CaseJudge | None = None,
    ) -> None:
        self.repository = repository
        self.config = config
        self.judge = judge

    def promote(
        self,
        answer: QaAnswer,
        *,
        judge_total: int,
        owning_node: str | None = None,
        confidentiality: str = "internal",
        subject_domain: str = "promoted_answer",
        version: str = "1.0",
        sources: tuple[SourceBlock, ...] = (),
    ) -> PromoteResult:
        source_id = answer_source_id(answer)
        if not answer.grounded:
            raise NotGroundedError("answer is not grounded")
        if judge_total < self.config.min_judge_total:
            raise BelowJudgeThresholdError(
                (
                    f"judge total {judge_total}<{self.config.min_judge_total}"
                    f"/{self.config.out_of}"
                ),
                judge_total=judge_total,
                min_judge_total=self.config.min_judge_total,
                out_of=self.config.out_of,
            )
        doc_id = document_id_for_answer(source_id)
        doc = DocumentId(doc_id)
        existing = self.repository.find_by_document(doc)
        if existing is not None:
            lang = LanguageCode(answer.language)
            draft = existing.draft_version(lang) or existing.find_active(lang)
            ver = str(draft.tag) if draft is not None else version
            raise AlreadyPromotedError(
                "knowledge item already registered for this answer",
                document_id=str(doc),
                version=ver,
                source_answer_id=source_id,
            )
        lang = LanguageCode(answer.language)
        node = NodeIdentifier(owning_node or answer.node)
        conf = Confidentiality(confidentiality)
        tag = VersionTag.parse(version)
        chunks = _chunk_answer(answer, str(doc))
        item = KnowledgeItem(
            item_id=KnowledgeItemId(str(doc)),
            document_id=doc,
            owning_node=node,
            confidentiality=conf,
            scope=KnowledgeScope(subject_domain, conf),
        )
        item.events.append(
            DomainEvent("KnowledgeItemRegistered", {"document_id": str(doc)})
        )
        draft = item.stage_draft(
            tag,
            lang,
            chunks,
            change_reason=f"promoted from answer {source_id}",
            diff_summary=f"judge_total={judge_total}; {answer.question[:120]}",
            metadata={
                "source_answer_id": source_id,
                "judge_total": judge_total,
            },
        )
        item.events.append(
            DomainEvent(
                "AnswerPromoted",
                {
                    "document_id": str(doc),
                    "source_answer_id": source_id,
                    "judge_total": judge_total,
                    "node": answer.node,
                },
            )
        )
        self.repository.save(item)
        return PromoteResult(
            document_id=str(doc),
            version=str(draft.tag),
            source_answer_id=source_id,
            judge_total=judge_total,
        )

    def promote_judged(
        self,
        answer: QaAnswer,
        *,
        sources: tuple[SourceBlock, ...] = (),
        owning_node: str | None = None,
        confidentiality: str = "internal",
        subject_domain: str = "promoted_answer",
        version: str = "1.0",
    ) -> PromoteResult:
        """Score the answer with the injected judge, then promote."""
        if self.judge is None:
            raise InvariantError("PromoteAnswer requires a judge for promote_judged")
        case = judge_case_from_answer(answer, sources=sources)
        judged = self.judge.judge(case)
        return self.promote(
            answer,
            judge_total=judged.total,
            owning_node=owning_node,
            confidentiality=confidentiality,
            subject_domain=subject_domain,
            version=version,
            sources=sources,
        )
