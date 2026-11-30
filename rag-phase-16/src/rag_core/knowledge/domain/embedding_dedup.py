"""Near-duplicate detection via embedding cosine similarity.

Pairs at or above ``same_threshold`` are duplicates. Pairs below
``borderline_low`` are distinct. Scores in ``[borderline_low, same_threshold)``
are asked of an LLM (same / different). Unit tests inject fake embedder/chat.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from itertools import combinations
from typing import Protocol

from rag_core.knowledge.domain.dedup import (
    ExactGroup,
    TextRecord,
    is_bilingual_pair,
)
from rag_core.rag.domain.vector import cosine
from rag_core.shared_kernel.errors import InvariantError

_FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")

# Domain-safe fallback for unit tests that build EmbeddingNearDedup without
# loading YAML. Production wiring loads
# config/prompts/knowledge/embedding_dedup.yaml (single source of truth).
DEFAULT_SYSTEM = (
    'Reply with one JSON object only: {"verdict": "same"} or {"verdict": "different"}.'
)


@dataclass(frozen=True)
class EmbeddingDedupConfig:
    same_threshold: float = 0.92
    borderline_low: float = 0.75

    def __post_init__(self) -> None:
        if not 0.0 < self.borderline_low <= self.same_threshold <= 1.0:
            raise InvariantError(
                "embedding dedup thresholds must satisfy "
                "0 < borderline_low <= same_threshold <= 1"
            )


@dataclass(frozen=True)
class TextPair:
    left: str
    right: str
    text_left: str
    text_right: str


@dataclass(frozen=True)
class DedupDecision:
    left: str
    right: str
    cosine: float
    verdict: str  # same | different
    source: str  # cosine | llm
    detail: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "left": self.left,
            "right": self.right,
            "cosine": round(self.cosine, 4),
            "verdict": self.verdict,
            "source": self.source,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class EmbeddingDedupBatchResult:
    decisions: list[DedupDecision]
    docs_embedded: int
    pairs_scored: int
    llm_calls: int
    same_count: int

    def to_dict(self) -> dict[str, object]:
        return {
            "docs_embedded": self.docs_embedded,
            "pairs_scored": self.pairs_scored,
            "llm_calls": self.llm_calls,
            "same_count": self.same_count,
            "same_pairs": [d.to_dict() for d in self.decisions if d.verdict == "same"],
            "decisions": [d.to_dict() for d in self.decisions],
        }


class EmbedderPort(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class DedupChatPort(Protocol):
    def generate(self, system: str, user: str) -> object: ...


def _pair_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def exact_pair_keys(exact_groups: list[ExactGroup]) -> set[tuple[str, str]]:
    """All unordered member pairs covered by exact duplicate groups."""
    out: set[tuple[str, str]] = set()
    for group in exact_groups:
        for a, b in combinations(group.members, 2):
            out.add(_pair_key(a, b))
    return out


def eligible_embedding_pairs(
    records: list[TextRecord],
    exact_pairs: set[tuple[str, str]],
) -> list[TextPair]:
    """Document pairs for embedding near-dedup (same exclusions as DuplicateFinder)."""
    by_key = {r.key: r for r in records}
    if len(by_key) != len(records):
        raise InvariantError("record keys must be unique")
    pairs: list[TextPair] = []
    for a, b in combinations(sorted(by_key), 2):
        left, right = by_key[a], by_key[b]
        if left.source == right.source:
            continue
        if is_bilingual_pair(left, right):
            continue
        if _pair_key(a, b) in exact_pairs:
            continue
        pairs.append(
            TextPair(left.key, right.key, left.text, right.text)
        )
    return pairs


def _parse_verdict(raw: str) -> str:
    text = _FENCE_RE.sub("", (raw or "").strip()).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise InvariantError("dedup LLM reply has no JSON object") from None
        data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise InvariantError("dedup LLM reply must be a JSON object")
    verdict = str(data.get("verdict", "")).strip().lower()
    if verdict not in {"same", "different"}:
        raise InvariantError(f"dedup LLM verdict must be same|different, got {verdict!r}")
    return verdict


@dataclass
class EmbeddingNearDedup:
    embedder: EmbedderPort
    chat: DedupChatPort | None = None
    config: EmbeddingDedupConfig = field(default_factory=EmbeddingDedupConfig)
    system: str = DEFAULT_SYSTEM

    def _decide_from_score(
        self, pair: TextPair, score: float
    ) -> tuple[DedupDecision, bool]:
        """Return (decision, used_llm)."""
        if score >= self.config.same_threshold:
            return (
                DedupDecision(
                    pair.left,
                    pair.right,
                    score,
                    "same",
                    "cosine",
                    "above same_threshold",
                ),
                False,
            )
        if score < self.config.borderline_low:
            return (
                DedupDecision(
                    pair.left,
                    pair.right,
                    score,
                    "different",
                    "cosine",
                    "below borderline_low",
                ),
                False,
            )
        if self.chat is None:
            raise InvariantError(
                "borderline pair requires a chat model for same/different"
            )
        user = (
            f"Text A ({pair.left}):\n{pair.text_left}\n\n"
            f"Text B ({pair.right}):\n{pair.text_right}\n\n"
            'Return {"verdict": "same"} or {"verdict": "different"}.'
        )
        result = self.chat.generate(self.system, user)
        raw = result.text if hasattr(result, "text") else str(result)
        verdict = _parse_verdict(raw)
        return (
            DedupDecision(
                pair.left, pair.right, score, verdict, "llm", "borderline band"
            ),
            True,
        )

    def decide_pair(self, pair: TextPair) -> DedupDecision:
        vectors = self.embedder.embed([pair.text_left, pair.text_right])
        if len(vectors) != 2:
            raise InvariantError("embedder must return one vector per text")
        score = float(cosine(vectors[0], vectors[1]))
        decision, _ = self._decide_from_score(pair, score)
        return decision

    def compare(self, pairs: list[TextPair]) -> list[DedupDecision]:
        return [self.decide_pair(p) for p in pairs]

    def compare_cached(self, pairs: list[TextPair]) -> EmbeddingDedupBatchResult:
        """Embed each unique id once, score all pairs from the vector cache."""
        if not pairs:
            return EmbeddingDedupBatchResult([], 0, 0, 0, 0)
        texts_by_id: dict[str, str] = {}
        for pair in pairs:
            texts_by_id.setdefault(pair.left, pair.text_left)
            texts_by_id.setdefault(pair.right, pair.text_right)
        ids = sorted(texts_by_id)
        vectors = self.embedder.embed([texts_by_id[i] for i in ids])
        if len(vectors) != len(ids):
            raise InvariantError("embedder must return one vector per text")
        by_id = dict(zip(ids, vectors, strict=True))
        decisions: list[DedupDecision] = []
        llm_calls = 0
        for pair in pairs:
            score = float(cosine(by_id[pair.left], by_id[pair.right]))
            decision, used_llm = self._decide_from_score(pair, score)
            if used_llm:
                llm_calls += 1
            decisions.append(decision)
        same_count = sum(1 for d in decisions if d.verdict == "same")
        return EmbeddingDedupBatchResult(
            decisions=decisions,
            docs_embedded=len(ids),
            pairs_scored=len(pairs),
            llm_calls=llm_calls,
            same_count=same_count,
        )
