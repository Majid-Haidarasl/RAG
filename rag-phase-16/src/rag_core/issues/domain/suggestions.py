"""Intake suggestions for a new issue (spec 12.1 steps 5, 6 and 9).

Deterministic and offline, like decomposition: the issue text is normalized
with the Phase 5 tokenizer and a phrase matches when all of its tokens occur.

* **Category.** Each ``CategoryRule`` lists English and Persian phrases for
  one ``IssueCategory``. An *umbrella* rule (delivery delay, AR-ISS-024:
  the hardware, software and contract paths are its sub-issues) wins when it
  hits the title. Otherwise title hits rank first, then description hits,
  then rule order. No hit means no suggestion; the declared category stays.
* **Priority** follows AR-SW-022 s.4: P1 is a *complete* outage only and a
  project delay alone is never P1; P2 is substantial partial impact (slow
  service, incompatibility, partial outage) or high/critical severity; P3 is
  a low-impact defect or ordinary request; P4 is low-severity planned work
  with no service impact. The requester's urgency words are not evidence.
* **Executors** come through the ``ExecutorSuggester`` port (the executors
  context implements it with the AR-EXE-023 matcher).

Suggestions never change the issue; the person registering it decides.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rag_core.issues.domain.model import Issue, IssueCategory, Priority, Severity
from rag_core.knowledge.domain.fingerprint import tokens

PRIORITY_SOURCE = "AR-SW-022"


@dataclass(frozen=True)
class CategoryRule:
    category: IssueCategory
    phrases: tuple[str, ...]
    umbrella: bool = False

    def hits(self, text_tokens: frozenset[str]) -> list[str]:
        out = []
        for phrase in self.phrases:
            toks = frozenset(tokens(phrase))
            if toks and toks <= text_tokens:
                out.append(phrase)
        return out


ARMANRAYAN_CATEGORY_RULES: tuple[CategoryRule, ...] = (
    CategoryRule(
        IssueCategory.DELIVERY_DELAY,
        ("delivery delay", "delayed delivery", "late delivery", "تأخیر تحویل"),
        umbrella=True,
    ),
    CategoryRule(
        IssueCategory.SUPPORT_INCIDENT,
        ("incident", "outage", "sla", "slow", "ticket", "رخداد", "قطعی", "کند"),
    ),
    CategoryRule(
        IssueCategory.HARDWARE,
        (
            "raid",
            "ram",
            "controller",
            "workstation",
            "startup",
            "motherboard",
            "سخت‌افزار",
            "کنترلر",
            "حافظه",
        ),
    ),
    CategoryRule(
        IssueCategory.SOFTWARE,
        ("driver", "client", "api", "bug", "software", "نرم‌افزار", "کلاینت", "درایور"),
    ),
    CategoryRule(
        IssueCategory.SCHEDULE,
        ("schedule", "slip", "slips", "deadline", "milestone", "زمان‌بندی"),
    ),
    CategoryRule(
        IssueCategory.CONTRACT,
        ("contract", "addendum", "amendment", "penalty", "قرارداد", "الحاقیه", "جریمه"),
    ),
    CategoryRule(
        IssueCategory.FINANCE,
        ("receivable", "invoice", "billing", "write-off", "مطالبات", "صورتحساب"),
    ),
    CategoryRule(
        IssueCategory.PROCUREMENT,
        ("rfp", "contractor selection", "outsourcing", "supplier", "tender", "مناقصه"),
    ),
    CategoryRule(IssueCategory.HANDOVER, ("handover", "hand over", "after-sales")),
    CategoryRule(
        IssueCategory.DESIGN, ("logo", "design", "wireframe", "طراحی", "لوگو")
    ),
)

COMPLETE_OUTAGE = (
    "complete outage",
    "total outage",
    "service down",
    "system down",
    "قطعی کامل",
)
PARTIAL_IMPACT = (
    "slow",
    "partial outage",
    "degraded",
    "incompatibility",
    "incompatible",
    "outage",
    "کند",
    "قطعی",
    "ناسازگاری",
)


@dataclass(frozen=True)
class CategorySuggestion:
    category: IssueCategory | None
    matched: tuple[str, ...] = ()
    scores: tuple[tuple[str, int], ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "category": self.category.value if self.category else None,
            "matched": list(self.matched),
            "scores": dict(self.scores),
        }


@dataclass(frozen=True)
class PrioritySuggestion:
    level: Priority
    reason: str
    matched: tuple[str, ...] = ()
    source: str = PRIORITY_SOURCE

    def to_dict(self) -> dict[str, object]:
        return {
            "level": self.level.value,
            "reason": self.reason,
            "matched": list(self.matched),
            "source": self.source,
        }


@dataclass(frozen=True)
class ExecutorSuggestion:
    executor_id: str
    name: str
    score: float
    item_id: str
    role: str = ""
    matched_terms: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "executor_id": self.executor_id,
            "name": self.name,
            "score": self.score,
            "item_id": self.item_id,
            "role": self.role,
            "matched_terms": list(self.matched_terms),
        }


@dataclass(frozen=True)
class IntakeSuggestions:
    category: CategorySuggestion
    priority: PrioritySuggestion
    executors: tuple[ExecutorSuggestion, ...] = ()
    subissues: tuple[str, ...] = field(default=())  # suggested sub-issue codes

    def to_dict(self) -> dict[str, object]:
        return {
            "category": self.category.to_dict(),
            "priority": self.priority.to_dict(),
            "executors": [e.to_dict() for e in self.executors],
            "subissues": list(self.subissues),
        }


def _phrase_hits(phrases: tuple[str, ...], text_tokens: frozenset[str]) -> list[str]:
    return [p for p in phrases if (t := frozenset(tokens(p))) and t <= text_tokens]


@dataclass(frozen=True)
class IntakeSuggester:
    rules: tuple[CategoryRule, ...] = ARMANRAYAN_CATEGORY_RULES

    def category(self, issue: Issue) -> CategorySuggestion:
        title = frozenset(tokens(f"{issue.title} {issue.title_fa}"))
        body = frozenset(tokens(f"{issue.description} {issue.description_fa}"))
        best: tuple[int, int, int, int] | None = None
        chosen: CategoryRule | None = None
        matched: list[str] = []
        scores: list[tuple[str, int]] = []
        for order, rule in enumerate(self.rules):
            in_title = rule.hits(title)
            in_body = [p for p in rule.hits(body) if p not in in_title]
            score = len(in_title) + len(in_body)
            if not score:
                continue
            scores.append((rule.category.value, score))
            key = (
                int(rule.umbrella and bool(in_title)),
                len(in_title),
                0 if in_title else len(in_body),
                -order,
            )
            if best is None or key > best:
                best, chosen, matched = key, rule, in_title + in_body
        return CategorySuggestion(
            chosen.category if chosen else None, tuple(matched), tuple(scores)
        )

    def priority(self, issue: Issue) -> PrioritySuggestion:
        text_tokens = frozenset(tokens(issue.text))
        outage = _phrase_hits(COMPLETE_OUTAGE, text_tokens)
        if outage:
            return PrioritySuggestion(
                Priority.P1, "complete service outage", tuple(outage)
            )
        impact = _phrase_hits(PARTIAL_IMPACT, text_tokens)
        if impact:
            return PrioritySuggestion(
                Priority.P2, "substantial partial service impact", tuple(impact)
            )
        if issue.severity in (Severity.HIGH, Severity.CRITICAL):
            return PrioritySuggestion(
                Priority.P2,
                f"{issue.severity.value} severity; a delay alone is not P1",
            )
        if issue.severity is Severity.LOW:
            return PrioritySuggestion(
                Priority.P4, "low severity planned work, no service impact"
            )
        return PrioritySuggestion(Priority.P3, "low impact or ordinary request")
