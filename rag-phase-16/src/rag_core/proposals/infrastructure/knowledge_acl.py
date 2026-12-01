"""Anti-corruption layer: proposal evaluation and bidder feedback -> knowledge documents.

Spec 7.1 lists evaluation reports and feedback documents as knowledge. Both
are built from registered data only:

* the evaluation report of one RFP (``AR-RFP-1403-07`` -> ``AR-EVL-1403-07``):
  one section per proposal with its weighted score lines, plus the decision;
* the feedback of one proposal (a stable ``AR-FBK-NNNN-NNNN`` id from the RFP
  and proposal ids): the feedback text and, when given, the spec 15.3 lists
  of the ``FeedbackReport``.
"""

from __future__ import annotations

from rag_core.knowledge.domain.generated import (
    GeneratedDocument,
    GeneratedKind,
    derived_document_id,
)
from rag_core.proposals.domain.evaluation import Evaluation, text
from rag_core.proposals.domain.feedback import FeedbackDraft, FeedbackReport
from rag_core.rfp.domain.blueprint import Blueprint
from rag_core.shared_kernel.errors import InvariantError

_LABELS = {
    "en": {
        "title_eval": "Proposal evaluation {rfp}",
        "title_fb": "Feedback on proposal {pid} to {rfp}",
        "weighted": "weighted score",
        "rank": "rank",
        "compliant": "compliant",
        "yes": "yes",
        "no": "no",
        "missing": "missing sections",
        "price": "price (million toman)",
        "duration": "duration (weeks)",
        "selected": "selected",
        "runner_up": "runner-up",
        "margin": "margin",
        "none": "none",
    },
    "fa": {
        "title_eval": "ارزیابی پیشنهادهای {rfp}",
        "title_fb": "بازخورد پیشنهاد {pid} به {rfp}",
        "weighted": "امتیاز وزن‌دار",
        "rank": "رتبه",
        "compliant": "منطبق",
        "yes": "بله",
        "no": "خیر",
        "missing": "بخش‌های مفقود",
        "price": "قیمت (میلیون تومان)",
        "duration": "مدت (هفته)",
        "selected": "منتخب",
        "runner_up": "رتبهٔ دوم",
        "margin": "اختلاف",
        "none": "ندارد",
    },
}


def _labels(language: str) -> dict[str, str]:
    if language not in _LABELS:
        raise InvariantError(f"unsupported language: {language!r}")
    return _LABELS[language]


def evaluation_document_id(rfp_id: str) -> str:
    if "-RFP-" in rfp_id:
        return rfp_id.replace("-RFP-", "-EVL-", 1)
    return derived_document_id("EVL", rfp_id)


def evaluation_document(
    evaluation: Evaluation, blueprint: Blueprint, language: str
) -> GeneratedDocument:
    if evaluation.rfp_id != blueprint.rfp_id:
        raise InvariantError(
            f"evaluation {evaluation.rfp_id} is not for blueprint {blueprint.rfp_id}"
        )
    t = _labels(language)
    sections: list[tuple[str, str]] = []
    for score in evaluation.scores:
        rows = [
            f"{line.criterion_id}: {text(line.score)} × {text(line.weight)} = {line.contribution}"
            for line in score.lines
        ]
        weighted = str(score.weighted) if score.weighted is not None else t["none"]
        rows.append(f"{t['weighted']}: {weighted}; {t['rank']}: {score.rank or '-'}")
        rows.append(f"{t['compliant']}: {t['yes'] if score.compliant else t['no']}")
        if score.missing_sections:
            rows.append(f"{t['missing']}: {', '.join(score.missing_sections)}")
        rows.append(f"{t['price']}: {text(score.price)}; {t['duration']}: {score.duration}")
        sections.append((score.proposal_id, "\n".join(rows)))
    winner, runner = evaluation.winner, evaluation.runner_up
    decision = [f"{t['selected']}: {winner.proposal_id if winner else t['none']}"]
    if runner is not None:
        decision.append(f"{t['runner_up']}: {runner.proposal_id}")
    if evaluation.margin is not None:
        decision.append(f"{t['margin']}: {evaluation.margin}")
    sections.append(("decision", "\n".join(decision)))
    return GeneratedDocument(
        document_id=evaluation_document_id(evaluation.rfp_id),
        kind=GeneratedKind.PROPOSAL_EVALUATION,
        language=language,
        title=t["title_eval"].format(rfp=evaluation.rfp_id),
        owning_node=blueprint.owner_node,
        sections=tuple(sections),
        origin_issues=tuple(blueprint.issues),
        source_refs=(evaluation.rfp_id,),
        metadata={
            "rfp_id": evaluation.rfp_id,
            "proposals": [s.proposal_id for s in evaluation.scores],
            "selected": winner.proposal_id if winner else "",
        },
    )


def feedback_document(
    draft: FeedbackDraft,
    blueprint: Blueprint,
    report: FeedbackReport | None = None,
) -> GeneratedDocument:
    if draft.rfp_id != blueprint.rfp_id:
        raise InvariantError(f"feedback {draft.rfp_id} is not for blueprint {blueprint.rfp_id}")
    t = _labels(draft.language)
    sections: list[tuple[str, str]] = [("feedback", draft.text)]
    if report is not None:
        for name in (
            "strengths",
            "weaknesses",
            "missing_requirements",
            "unclear_assumptions",
            "technical_risks",
            "ambiguities",
        ):
            values = getattr(report, name)
            if values:
                sections.append((name, "\n".join(values)))
        if report.recommendation:
            sections.append(("recommendation", report.recommendation))
    metadata: dict[str, object] = {"rfp_id": draft.rfp_id, "proposal_id": draft.proposal_id}
    if report is not None and report.score is not None:
        metadata["score"] = report.score
    return GeneratedDocument(
        document_id=derived_document_id("FBK", draft.rfp_id, draft.proposal_id),
        kind=GeneratedKind.FEEDBACK,
        language=draft.language,
        title=t["title_fb"].format(pid=draft.proposal_id, rfp=draft.rfp_id),
        owning_node=blueprint.owner_node,
        sections=tuple(sections),
        origin_issues=tuple(blueprint.issues),
        source_refs=(draft.rfp_id, evaluation_document_id(draft.rfp_id)),
        metadata=metadata,
    )
