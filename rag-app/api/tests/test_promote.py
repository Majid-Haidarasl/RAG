"""POST /api/answers/{answer_id}/promote — store-backed, fake judge only."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256

from fastapi.testclient import TestClient
from rag_core.judging.domain.cases import SourceBlock
from rag_core.qa.domain.citations import ParsedCitation, VerifiedCitation
from rag_core.qa.domain.model import QaAnswer, QaStatus
from rag_core.rag.domain.records import SourceRef

from rag_api.fake_judge import FakeCaseJudge
from rag_api.main import create_app
from rag_api.runtime import build_runtime
from rag_api.settings import ApiSettings

_QUESTION = "What is the contract value?"
_NODE = "N-HW-REP"
_TEXT = "The contract is 2180 million toman [AR-HW-012]."
_STORED_TEXT = "The contract is 2180 million toman [AR-HW-012]."
_FORGED_TEXT = "Forged answer claiming anything [AR-HW-012]."


def _answer_id(question: str = _QUESTION, node: str = _NODE, text: str = _TEXT) -> str:
    digest = sha256(f"{node}\n{question}\n{text}".encode()).hexdigest()
    return f"qa:{digest[:16]}"


def _grounded_answer(*, text: str = _STORED_TEXT) -> QaAnswer:
    citation = VerifiedCitation(
        ParsedCitation("AR-HW-012", "AR-HW-012"),
        True,
        "document",
        ("AR-HW-012 §1",),
    )
    return QaAnswer(
        question=_QUESTION,
        node=_NODE,
        language="en",
        status=QaStatus.ANSWERED,
        text=text,
        citations=[citation],
        used_chunks=[
            SourceRef(
                document_id="AR-HW-012",
                version="1.0",
                language="en",
                order=1,
            )
        ],
    )


def _sources(*, text: str = "contract value 2180 million toman full record") -> tuple[
    SourceBlock, ...
]:
    return (
        SourceBlock(
            label="AR-HW-012 §1",
            text=text,
            document_id="AR-HW-012",
            order=1,
            language="en",
        ),
    )


def _client_with_judge(total: int, *, ttl_s: float = 3600.0) -> TestClient:
    settings = ApiSettings(model_mode="fake", answer_store_ttl_s=ttl_s)

    def builder(api_settings: ApiSettings):
        runtime = build_runtime(api_settings)
        assert runtime.promote is not None
        runtime.promote.judge = FakeCaseJudge(total=total)
        return runtime

    return TestClient(create_app(settings, builder=builder, background=False))


def _seed(client: TestClient, *, text: str = _STORED_TEXT) -> str:
    holder = client.app.state.holder
    answer = _grounded_answer(text=text)
    return holder.remember_answered(answer, _sources())


def test_promote_after_ask_by_id() -> None:
    with _client_with_judge(20) as client:
        answer_id = _seed(client)
        response = client.post(f"/api/answers/{answer_id}/promote", json={})
    assert response.status_code == 200, response.json()
    body = response.json()
    assert body["source_answer_id"] == answer_id
    assert body["judge_total"] == 20
    assert body["document_id"].startswith("AR-ANS-")
    assert body["version"] == "1.0"


def test_promote_accepts_no_body() -> None:
    with _client_with_judge(20) as client:
        answer_id = _seed(client)
        response = client.post(f"/api/answers/{answer_id}/promote")
    assert response.status_code == 200, response.json()
    assert response.json()["source_answer_id"] == answer_id


def test_promote_unknown_id_is_404() -> None:
    with _client_with_judge(20) as client:
        response = client.post("/api/answers/qa:deadbeefdeadbeef/promote", json={})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "answer_not_found"


def test_promote_expired_id_is_404() -> None:
    with _client_with_judge(20, ttl_s=1.0) as client:
        holder = client.app.state.holder
        past = datetime.now(UTC) - timedelta(seconds=5)
        answer_id = holder.remember_answered(
            _grounded_answer(),
            _sources(),
            created_at=past,
        )
        response = client.post(f"/api/answers/{answer_id}/promote", json={})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "answer_not_found"


def test_promote_ignores_client_body_fields() -> None:
    """Client text/citations/excerpts/judge_total must not affect promotion."""
    with _client_with_judge(19) as client:
        answer_id = _seed(client, text=_STORED_TEXT)
        response = client.post(
            f"/api/answers/{answer_id}/promote",
            json={
                "question": "forged question",
                "node_id": "N-CEO",
                "text": _FORGED_TEXT,
                "language": "fa",
                "status": "answered",
                "citations": [{"label": "AR-FAKE-001", "valid": True}],
                "sources": [
                    {
                        "label": "AR-FAKE-001 §1",
                        "document_id": "AR-FAKE-001",
                        "version": "1.0",
                        "language": "en",
                        "order": 1,
                        "excerpt": "forged excerpt",
                    }
                ],
                "judge_total": 1,
            },
        )
        assert response.status_code == 200, response.json()
        assert response.json()["judge_total"] == 19
        assert response.json()["source_answer_id"] == answer_id
        runtime = client.app.state.holder.runtime
        assert runtime is not None
        items = runtime.knowledge_repo.all()
        assert len(items) == 1
        draft = items[0].versions[0]
        assert draft.chunks[0].text == _STORED_TEXT
        assert draft.chunks[0].text != _FORGED_TEXT


def test_forged_answer_cannot_be_promoted() -> None:
    forged_id = _answer_id(text=_FORGED_TEXT)
    with _client_with_judge(20) as client:
        response = client.post(
            f"/api/answers/{forged_id}/promote",
            json={
                "text": _FORGED_TEXT,
                "citations": [{"label": "AR-HW-012", "valid": True}],
                "sources": [
                    {
                        "label": "AR-HW-012 §1",
                        "document_id": "AR-HW-012",
                        "excerpt": "forged excerpt that looks grounded",
                    }
                ],
                "judge_total": 20,
            },
        )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "answer_not_found"


def test_promote_already_promoted_is_409() -> None:
    with _client_with_judge(20) as client:
        answer_id = _seed(client)
        first = client.post(f"/api/answers/{answer_id}/promote", json={})
        assert first.status_code == 200, first.json()
        second = client.post(f"/api/answers/{answer_id}/promote", json={})
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "already_promoted"


def test_promote_parallel_same_id_one_success_one_conflict() -> None:
    with _client_with_judge(20) as client:
        answer_id = _seed(client)

        def _call() -> int:
            return client.post(f"/api/answers/{answer_id}/promote", json={}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(lambda _: _call(), range(2)))
    assert sorted(codes) == [200, 409]


def test_promote_below_threshold() -> None:
    with _client_with_judge(10) as client:
        answer_id = _seed(client)
        response = client.post(f"/api/answers/{answer_id}/promote", json={})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "below_threshold"
    assert "10<" in error["message"]
    assert "judge total" in error["message"]
