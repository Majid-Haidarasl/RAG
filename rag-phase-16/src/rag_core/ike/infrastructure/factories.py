"""Wire IKE application services with their shipped YAML prompts."""

from __future__ import annotations

from pathlib import Path

from rag_core.ike.application.services import IkeSummaryService
from rag_core.ike.domain.ports import SummaryChatPort
from rag_core.ike.domain.prompts import IkeSummaryPromptSet
from rag_core.ike.infrastructure.prompt_yaml import load_ike_summary_prompts
from rag_core.shared_kernel.fact_ports import FactValidator

DEFAULT_IKE_PROMPTS_DIR = (
    Path(__file__).resolve().parents[4] / "config" / "prompts" / "ike"
)


def ike_summary_service(
    validator: FactValidator,
    chat: SummaryChatPort | None = None,
    prompts: IkeSummaryPromptSet | None = None,
) -> IkeSummaryService:
    return IkeSummaryService(
        validator,
        chat,
        prompts or load_ike_summary_prompts(DEFAULT_IKE_PROMPTS_DIR),
    )
