"""POST /api/answers/{answer_id}/promote — fake judge only."""

from __future__ import annotations

from hashlib import sha256

from fastapi.testclient import TestClient

from rag_api.fake_judge import FakeCaseJudge
from rag_api.main import create_app
from rag_api.runtime import build_runtime
from rag_api.settings import ApiSettings

_QUESTION = "What is the contract value?"
_NODE = "N-HW-REP"
_TEXT = "The contract is 2180 million toman [AR-HW-012]."


def _answer_id(question: str = _QUESTION, node: str = _NODE, text: str = _TEXT) -> str:
    digest = sha256(f"{node}\n{question}\n{text}".encode()).hexdigest()
    return f"qa:{digest[:16]}"


def _body(**extra: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "question": _QUESTION,
        "node_id": _NODE,
        "text": _TEXT,
        "language": "en",
        "status": "answered",
        "citations": [{"label": "AR-HW-012", "valid": True, "granularity": "document"}],
        "sources": [
            {
                "label": "AR-HW-012 §1",
                "document_id": "AR-HW-012",
                "version": "1.0",
                "language": "en",
                "order": 1,
                "excerpt": "contract value 2180 million toman",
            }
        ],
    }
    payload.update(extra)
    return payload


def _client_with_judge(total: int) -> TestClient:
    settings = ApiSettings(model_mode="fake")

    def builder(api_settings: ApiSettings):
        runtime = build_runtime(api_settings)
        assert runtime.promote is not None
        runtime.promote.judge = FakeCaseJudge(total=total)
        return runtime

    return TestClient(create_app(settings, builder=builder, background=False))


def test_promote_happy_path() -> None:
    with _client_with_judge(20) as client:
        response = client.post(
            f"/api/answers/{_answer_id()}/promote",
            json=_body(),
        )
    assert response.status_code == 200, response.json()
    body = response.json()
    assert body["source_answer_id"] == _answer_id()
    assert body["judge_total"] == 20
    assert body["document_id"].startswith("AR-ANS-")
    assert body["version"] == "1.0"


def test_promote_below_threshold() -> None:
    with _client_with_judge(10) as client:
        response = client.post(
            f"/api/answers/{_answer_id()}/promote",
            json=_body(),
        )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "below_threshold"
    assert "10<" in error["message"]
    assert "judge total" in error["message"]


def test_promote_already_promoted_is_409() -> None:
    with _client_with_judge(20) as client:
        first = client.post(f"/api/answers/{_answer_id()}/promote", json=_body())
        assert first.status_code == 200, first.json()
        second = client.post(f"/api/answers/{_answer_id()}/promote", json=_body())
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "already_promoted"


def test_client_judge_total_is_ignored() -> None:
    """A judge_total field in the body must not change the server-computed score."""
    with _client_with_judge(19) as client:
        response = client.post(
            f"/api/answers/{_answer_id()}/promote",
            json=_body(judge_total=1),
        )
    assert response.status_code == 200, response.json()
    assert response.json()["judge_total"] == 19


def test_promote_answer_id_mismatch() -> None:
    with _client_with_judge(20) as client:
        response = client.post(
            "/api/answers/qa:deadbeefdeadbeef/promote",
            json=_body(),
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "answer_id_mismatch"
