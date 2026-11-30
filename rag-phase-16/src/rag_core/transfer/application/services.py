"""Phase 11 transfer use cases.

* ``TransferService`` — builds and reviews one node's package for one cycle
  step (the cycle processor of the ``processing`` context calls it once per
  node, bottom-up).
* ``SuggestionService`` — optional AI transfer suggestions through a chat port
  (qwen3:8b via Ollama in production, a fake in tests).
* ``DeliverLatestPackage`` — UC-09: parent pulls the latest accepted package.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any, Protocol

from rag_core.hierarchy.domain.model import Organization
from rag_core.models.domain.ports import LlmResult
from rag_core.shared_kernel.errors import InvariantError, NotFoundError
from rag_core.shared_kernel.fact_ports import FactValidator
from rag_core.shared_kernel.identifiers import NodeIdentifier
from rag_core.transfer.domain.builder import PackageDraft, TransferPackageBuilder
from rag_core.transfer.domain.delivery import DeliveryResult, score_from_payload
from rag_core.transfer.domain.items import NodeKnowledge
from rag_core.transfer.domain.levels import (
    DEFAULT_MIN_JUDGE_SCORE,
    RuleBook,
    resolve_min_judge_score,
)
from rag_core.transfer.domain.prompts import TransferPromptSet
from rag_core.transfer.domain.review import (
    BuiltPackage,
    PackageJudgePort,
    PackageReviewer,
)
from rag_core.transfer.domain.suggestions import (
    SuggestionParseError,
    TransferSuggestion,
    check_suggestion,
    parse_suggestion,
    suggestion_prompt,
)


class TransferStorePort(Protocol):
    """Port: the persisted packages a parent can pull (``SqliteTransferStore``)."""

    def accepted_for_delivery(
        self, cycle_id: str, source_node: str
    ) -> tuple[dict[str, Any] | None, str | None]: ...

    def log_delivery(
        self,
        *,
        requester: str,
        source_node: str,
        cycle_id: str,
        revision: int,
        warning: str,
    ) -> dict[str, Any]: ...


class DeliveryLogPort(Protocol):
    """Port: optional delivery log export (CSV in production)."""

    def append(
        self,
        cycle_id: str,
        *,
        requester: str,
        source_node: str,
        revision: int,
        warning: str,
        delivered_at: str,
    ) -> None: ...


class StepLike(Protocol):
    source_node: str
    target_node: str
    target_layer: int


class TransferService:
    def __init__(
        self,
        knowledge: Mapping[str, NodeKnowledge],
        rules: RuleBook,
        builder: TransferPackageBuilder,
        reviewer: PackageReviewer,
        *,
        layer_min_judge: Mapping[int, int | None] | None = None,
        default_min_judge: int = DEFAULT_MIN_JUDGE_SCORE,
    ) -> None:
        self.knowledge = dict(knowledge)
        self.rules = rules
        self.builder = builder
        self.reviewer = reviewer
        self.layer_min_judge = dict(layer_min_judge or {})
        self.default_min_judge = default_min_judge

    def knowledge_of(self, node_id: str, layer: int) -> NodeKnowledge:
        found = self.knowledge.get(node_id)
        return found if found is not None else NodeKnowledge(node_id, layer, node_id)

    def _min_judge_for_layer(self, layer: int) -> int:
        if layer in self.layer_min_judge:
            return resolve_min_judge_score(
                self.layer_min_judge[layer], self.default_min_judge
            )
        return self.default_min_judge

    def draft(
        self,
        cycle_id: str,
        step: StepLike,
        received: list[Any],
        expected_children: int = 0,
    ) -> PackageDraft:
        rule = self.rules.for_layer(step.target_layer)
        sender = self.knowledge_of(step.source_node, step.target_layer + 1)
        return self.builder.build(
            cycle_id,
            sender,
            step.target_node,
            rule,
            received,
            expected_children=expected_children,
            min_judge_score=self._min_judge_for_layer(step.target_layer),
        )

    def transfer(
        self,
        cycle_id: str,
        step: StepLike,
        received: list[Any],
        expected_children: int = 0,
    ) -> BuiltPackage:
        return self.reviewer.review(
            self.draft(cycle_id, step, received, expected_children)
        )


class SuggestionChatPort(Protocol):
    def generate(self, system: str, user: str) -> LlmResult: ...


class SuggestionService:
    def __init__(
        self,
        chat: SuggestionChatPort,
        validator: FactValidator,
        judge: PackageJudgePort | None = None,
        prompts: TransferPromptSet | None = None,
    ) -> None:
        self.chat = chat
        self.validator = validator
        self.judge = judge
        if prompts is None:
            raise InvariantError(
                "SuggestionService needs a TransferPromptSet; use "
                "transfer.infrastructure.factories.suggestion_service for the YAML defaults"
            )
        self.prompts = prompts

    def suggest(self, draft: PackageDraft, language: str) -> TransferSuggestion:
        if language not in {"fa", "en"}:
            raise InvariantError(f"unsupported suggestion language {language!r}")
        system, user = suggestion_prompt(draft, language, self.prompts)
        out = TransferSuggestion(
            draft.cycle_id,
            draft.source_node,
            draft.target_node,
            language,
            status="error",
        )
        t0 = time.perf_counter()
        try:
            result = self.chat.generate(system, user)
        except Exception as exc:  # noqa: BLE001 - a failed model call is a reported error, not a crash
            out.seconds = time.perf_counter() - t0
            out.error = f"{type(exc).__name__}: {exc}"
            return out
        out.seconds = time.perf_counter() - t0
        out.raw = result.text
        out.prompt_tokens = result.prompt_tokens
        out.completion_tokens = result.completion_tokens
        try:
            out.parsed = parse_suggestion(result.text)
        except SuggestionParseError as exc:
            out.error = str(exc)
            return out
        out.check = check_suggestion(out.parsed, draft, self.validator)
        accepted = out.check.ok
        if self.judge is not None:
            verdicts = self.judge.judge_package(draft, language, out.parsed.summary)
            out.verdicts = [v.to_dict() for v in verdicts]
            accepted = accepted and all(v.accepted for v in verdicts)
        out.status = "accepted" if accepted else "rejected"
        return out


class DeliverLatestPackage:
    """UC-09: deliver the latest accepted package of ``source_node`` to its parent."""

    def __init__(
        self,
        store: TransferStorePort,
        organization: Organization,
        *,
        delivery_log: DeliveryLogPort | None = None,
    ) -> None:
        self.store = store
        self.organization = organization
        self.delivery_log = delivery_log

    def deliver(
        self, requesting_node: str, source_node: str, cycle_id: str
    ) -> DeliveryResult:
        source = self.organization.get(NodeIdentifier(source_node))
        parent = source.parent_id
        if parent is None or str(parent) != requesting_node:
            raise InvariantError(
                f"{requesting_node} is not the parent of {source_node}"
            )
        row, warning = self.store.accepted_for_delivery(cycle_id, source_node)
        if row is None:
            raise NotFoundError(
                f"no accepted package for {source_node} in cycle {cycle_id}"
            )
        logged = self.store.log_delivery(
            requester=requesting_node,
            source_node=source_node,
            cycle_id=cycle_id,
            revision=int(row["revision"]),
            warning=warning or "",
        )
        if self.delivery_log is not None:
            self.delivery_log.append(
                cycle_id,
                requester=requesting_node,
                source_node=source_node,
                revision=int(row["revision"]),
                warning=warning or "",
                delivered_at=logged["delivered_at"],
            )
        return DeliveryResult(
            source_node=source_node,
            revision=int(row["revision"]),
            content_hash=str(row["content_hash"]),
            score=score_from_payload(row.get("payload")),
            warning=warning,
            payload=row.get("payload"),
        )
