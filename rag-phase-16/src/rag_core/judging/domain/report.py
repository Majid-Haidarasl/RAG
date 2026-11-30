"""Spec 16.2 judge output: score, accept/reject, explanation and review flags.

``JudgeReport`` is derived from a ``JudgeResult`` without another model call:
the policy reasons (``total 15<18``, ``grounding 3<4``, ``missing:citation``,
``error:…``) and the judge notes (rule-judge tags such as ``unsupported:…``,
``too_long``, ``items:2/3``, ``lead_missing:…``; free-text ``issues`` from the
LLM judge) are sorted into the spec fields. Any result that is not accepted is
marked ``needs_human_review`` and lists the spec 16.2 follow-up actions that
apply (regenerate, request more detail, reduce detail, add source citations,
mark for human review).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from rag_core.judging.domain.threshold import Decision, PolicyOutcome

ACTION_REGENERATE = "regenerate"
ACTION_MORE_DETAIL = "request_more_detail"
ACTION_LESS_DETAIL = "reduce_detail"
ACTION_ADD_CITATIONS = "add_source_citations"
ACTION_HUMAN_REVIEW = "mark_for_human_review"

_CRITERION_BELOW = re.compile(r"^([a-z_]+) (\d+)<(\d+)$")
_RATIO = re.compile(r"^(items|gaps|facts):(\d+)/(\d+)$")
_CITATION_NOTES = ("no_citation", "sparse_citations", "invalid_citation:", "no_sources")
_DETAIL_CRITERIA = {"completeness"}

SUGGESTIONS = {
    ACTION_REGENERATE: "Regenerate the output; the judge reply or the output itself was not usable.",
    ACTION_MORE_DETAIL: "Add the missing information listed in missing_information.",
    ACTION_LESS_DETAIL: "Shorten the output to the level of detail of the target layer.",
    ACTION_ADD_CITATIONS: "Add or correct source citations for every statement.",
    "remove_unsupported": "Remove or source the unsupported claims.",
}


@dataclass(frozen=True)
class JudgeReport:
    score: int
    out_of: int
    accepted: bool
    decision: str
    explanation: str
    missing_information: tuple[str, ...] = ()
    unsupported_claims: tuple[str, ...] = ()
    too_much_detail: bool = False
    too_little_detail: bool = False
    revision_suggestions: tuple[str, ...] = ()
    needs_human_review: bool = False
    actions: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "out_of": self.out_of,
            "accepted": self.accepted,
            "decision": self.decision,
            "explanation": self.explanation,
            "missing_information": list(self.missing_information),
            "unsupported_claims": list(self.unsupported_claims),
            "too_much_detail": self.too_much_detail,
            "too_little_detail": self.too_little_detail,
            "revision_suggestions": list(self.revision_suggestions),
            "needs_human_review": self.needs_human_review,
            "actions": list(self.actions),
        }


def build_report(
    outcome: PolicyOutcome,
    notes: tuple[str, ...] = (),
    *,
    free_text_notes: bool = False,
) -> JudgeReport:
    """``free_text_notes``: the notes are LLM ``issues`` (kept in the explanation);
    otherwise they are rule-judge tags and unknown tags are left out."""
    missing: list[str] = []
    unsupported: list[str] = []
    issues: list[str] = []
    too_much = False
    too_little = False
    citations = False
    for reason in outcome.reasons:
        if reason.startswith("missing:"):
            missing.append(f"criterion {reason.split(':', 1)[1]} not scored")
        m = _CRITERION_BELOW.match(reason)
        if m and m.group(1) in _DETAIL_CRITERIA:
            too_little = True
        if m and m.group(1) == "citation":
            citations = True
    for note in notes:
        ratio = _RATIO.match(note)
        if note.startswith("unsupported:"):
            unsupported.append(note.split(":", 1)[1])
        elif note == "too_long":
            too_much = True
        elif note.startswith("lead_missing:"):
            missing.append(f"lead executor for {note.split(':', 1)[1]}")
            too_little = True
        elif ratio and ratio.group(1) in {"items", "gaps"}:
            found, total = int(ratio.group(2)), int(ratio.group(3))
            if found < total:
                missing.append(f"{ratio.group(1)} {found}/{total} mentioned")
                too_little = True
        elif note == "no_sources":
            missing.append("source evidence")
            citations = True
        elif note.startswith(_CITATION_NOTES):
            citations = True
        elif free_text_notes:
            issues.append(note)
    accepted = outcome.decision is Decision.ACCEPT
    error = outcome.decision is Decision.ERROR
    actions: list[str] = []
    if not accepted:
        if error or unsupported:
            actions.append(ACTION_REGENERATE)
        if too_little:
            actions.append(ACTION_MORE_DETAIL)
        if too_much:
            actions.append(ACTION_LESS_DETAIL)
        if citations:
            actions.append(ACTION_ADD_CITATIONS)
        actions.append(ACTION_HUMAN_REVIEW)
    suggestions = [SUGGESTIONS[a] for a in actions if a in SUGGESTIONS]
    if unsupported and not accepted:
        suggestions.append(SUGGESTIONS["remove_unsupported"])
    head = f"{outcome.decision.value} {outcome.total}/{outcome.out_of}"
    detail = "; ".join([*outcome.reasons, *issues])
    return JudgeReport(
        score=outcome.total,
        out_of=outcome.out_of,
        accepted=accepted,
        decision=outcome.decision.value,
        explanation=f"{head}: {detail}" if detail else head,
        missing_information=tuple(missing),
        unsupported_claims=tuple(unsupported),
        too_much_detail=too_much,
        too_little_detail=too_little,
        revision_suggestions=tuple(suggestions),
        needs_human_review=not accepted,
        actions=tuple(actions),
    )
