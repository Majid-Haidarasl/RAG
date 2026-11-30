"""Unit tests for AnswerStore LRU + TTL."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from rag_core.judging.domain.cases import SourceBlock
from rag_core.qa.domain.model import QaAnswer, QaStatus

from rag_api.answer_store import AnswerStore


def _answer(text: str = "hello [AR-HW-012]") -> QaAnswer:
    return QaAnswer("q", "N-HW-REP", "en", QaStatus.ANSWERED, text)


def _sources() -> tuple[SourceBlock, ...]:
    return (
        SourceBlock(
            label="AR-HW-012 §1",
            text="full server text",
            document_id="AR-HW-012",
            order=1,
            language="en",
        ),
    )


def test_put_get_returns_copy() -> None:
    store = AnswerStore(max_size=8, ttl_s=60.0)
    store.put("qa:one", _answer(), _sources())
    loaded = store.get("qa:one")
    assert loaded is not None
    assert loaded.answer.text == "hello [AR-HW-012]"
    assert loaded.sources[0].text == "full server text"
    loaded.answer.text = "mutated"
    assert store.get("qa:one") is not None
    assert store.get("qa:one").answer.text == "hello [AR-HW-012]"


def test_unknown_id_returns_none() -> None:
    store = AnswerStore(max_size=8, ttl_s=60.0)
    assert store.get("qa:missing") is None


def test_ttl_expiry_returns_none() -> None:
    store = AnswerStore(max_size=8, ttl_s=1.0)
    past = datetime.now(UTC) - timedelta(seconds=5)
    store.put("qa:old", _answer(), _sources(), created_at=past)
    assert store.get("qa:old") is None


def test_lru_evicts_oldest() -> None:
    store = AnswerStore(max_size=2, ttl_s=60.0)
    store.put("qa:a", _answer("a"), _sources())
    store.put("qa:b", _answer("b"), _sources())
    store.put("qa:c", _answer("c"), _sources())
    assert store.get("qa:a") is None
    assert store.get("qa:b") is not None
    assert store.get("qa:c") is not None


def test_get_refreshes_lru_order() -> None:
    store = AnswerStore(max_size=2, ttl_s=60.0)
    store.put("qa:a", _answer("a"), _sources())
    store.put("qa:b", _answer("b"), _sources())
    assert store.get("qa:a") is not None
    store.put("qa:c", _answer("c"), _sources())
    assert store.get("qa:a") is not None
    assert store.get("qa:b") is None
    assert store.get("qa:c") is not None


def test_overwrite_refreshes_entry() -> None:
    store = AnswerStore(max_size=8, ttl_s=60.0)
    store.put("qa:one", _answer("first"), _sources())
    store.put("qa:one", _answer("second"), _sources())
    loaded = store.get("qa:one")
    assert loaded is not None
    assert loaded.answer.text == "second"


def test_invalid_ctor_args() -> None:
    with pytest.raises(ValueError):
        AnswerStore(max_size=0, ttl_s=1.0)
    with pytest.raises(ValueError):
        AnswerStore(max_size=1, ttl_s=0.0)
