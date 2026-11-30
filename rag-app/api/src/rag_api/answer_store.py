"""Bounded in-memory store for recent QaAnswers (lost on process restart)."""

from __future__ import annotations

import copy
import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from rag_core.judging.domain.cases import SourceBlock
from rag_core.qa.domain.model import QaAnswer


@dataclass(frozen=True)
class StoredAnswer:
    answer_id: str
    answer: QaAnswer
    sources: tuple[SourceBlock, ...]
    created_at: datetime


class AnswerStore:
    """LRU + TTL cache of server-built answers keyed by ``answer_id``."""

    def __init__(self, *, max_size: int, ttl_s: float) -> None:
        if max_size < 1:
            raise ValueError("max_size must be >= 1")
        if ttl_s <= 0:
            raise ValueError("ttl_s must be > 0")
        self._max_size = max_size
        self._ttl = timedelta(seconds=ttl_s)
        self._items: OrderedDict[str, StoredAnswer] = OrderedDict()
        self._lock = threading.Lock()

    def put(
        self,
        answer_id: str,
        answer: QaAnswer,
        sources: tuple[SourceBlock, ...],
        *,
        created_at: datetime | None = None,
    ) -> StoredAnswer:
        entry = StoredAnswer(
            answer_id=answer_id,
            answer=copy.deepcopy(answer),
            sources=tuple(sources),
            created_at=created_at or datetime.now(UTC),
        )
        with self._lock:
            self._items.pop(answer_id, None)
            self._items[answer_id] = entry
            while len(self._items) > self._max_size:
                self._items.popitem(last=False)
        return entry

    def get(self, answer_id: str) -> StoredAnswer | None:
        with self._lock:
            entry = self._items.get(answer_id)
            if entry is None:
                return None
            if datetime.now(UTC) - entry.created_at > self._ttl:
                self._items.pop(answer_id, None)
                return None
            self._items.move_to_end(answer_id)
            return StoredAnswer(
                answer_id=entry.answer_id,
                answer=copy.deepcopy(entry.answer),
                sources=entry.sources,
                created_at=entry.created_at,
            )
