"""AskResponse.related maps RelatedRefs from QaAnswer."""

from __future__ import annotations

from unittest.mock import MagicMock

from rag_core.qa.domain.model import QaAnswer, QaStatus, RelatedRefs

from rag_api.mapping import to_ask_response


def test_to_ask_response_includes_related() -> None:
    answer = QaAnswer(
        "q",
        "N-CEO",
        "en",
        QaStatus.NOT_FOUND_IN_SCOPE,
        "",
        related=RelatedRefs(
            documents=["AR-HW-012"],
            issues=["AR-ISS-024"],
            executors=["EX-SAEED-AKBARI"],
        ),
    )
    runtime = MagicMock()
    runtime.scope.org.get.side_effect = Exception("unused")
    # node_name_fa catches NotFoundError; stub scope to avoid attribute errors
    from rag_core.shared_kernel.errors import NotFoundError

    runtime.scope.org.get.side_effect = NotFoundError("x")
    out = to_ask_response(answer, runtime)
    assert out.related.documents == ["AR-HW-012"]
    assert out.related.issues == ["AR-ISS-024"]
    assert out.related.executors == ["EX-SAEED-AKBARI"]
