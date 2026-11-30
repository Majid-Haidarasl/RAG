"""Wire transfer application services with their shipped YAML prompts and CSV log."""

from __future__ import annotations

from pathlib import Path

from rag_core.shared_kernel.fact_ports import FactValidator
from rag_core.transfer.application.services import (
    SuggestionChatPort,
    SuggestionService,
)
from rag_core.transfer.domain.prompts import TransferPromptSet
from rag_core.transfer.domain.review import PackageJudgePort
from rag_core.transfer.infrastructure.csv_export import append_delivery
from rag_core.transfer.infrastructure.prompt_yaml import load_transfer_prompts

DEFAULT_TRANSFER_PROMPTS_DIR = (
    Path(__file__).resolve().parents[4] / "config" / "prompts" / "transfer"
)


def suggestion_service(
    chat: SuggestionChatPort,
    validator: FactValidator,
    judge: PackageJudgePort | None = None,
    prompts: TransferPromptSet | None = None,
) -> SuggestionService:
    return SuggestionService(
        chat,
        validator,
        judge,
        prompts or load_transfer_prompts(DEFAULT_TRANSFER_PROMPTS_DIR),
    )


class CsvDeliveryLog:
    """``DeliveryLogPort``: one ``deliveries.csv`` per cycle under ``out_dir``."""

    def __init__(self, out_dir: Path | str) -> None:
        self.out_dir = Path(out_dir)

    def append(
        self,
        cycle_id: str,
        *,
        requester: str,
        source_node: str,
        revision: int,
        warning: str,
        delivered_at: str,
    ) -> None:
        append_delivery(
            self.out_dir,
            cycle_id,
            requester=requester,
            source_node=source_node,
            revision=revision,
            warning=warning,
            delivered_at=delivered_at,
        )
