"""Load versioned IKE summary prompts from ``config/prompts/ike/*.yaml``."""

from __future__ import annotations

from pathlib import Path

import yaml

from rag_core.ike.domain.prompts import IkeSummaryPromptSet
from rag_core.shared_kernel.errors import InvariantError

__all__ = ["IkeSummaryPromptSet", "load_ike_summary_prompts"]


def load_ike_summary_prompts(
    directory: Path, prompt_id: str = "ike.summary"
) -> IkeSummaryPromptSet:
    directory = Path(directory)
    docs: dict[str, dict] = {}
    for path in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if "id" not in data:
            raise InvariantError(f"{path.name}: missing id")
        docs[data["id"]] = data
    if prompt_id not in docs:
        raise InvariantError(f"ike prompt {prompt_id!r} not found in {directory}")
    data = docs[prompt_id]
    required = ("system_en", "system_fa", "user_en", "user_fa")
    missing = [k for k in required if k not in data]
    if missing:
        raise InvariantError(f"{prompt_id}: missing keys {', '.join(missing)}")
    return IkeSummaryPromptSet(
        prompt_id=data["id"],
        version=str(data.get("version", "0")),
        system_en=str(data["system_en"]).rstrip("\n"),
        system_fa=str(data["system_fa"]).rstrip("\n"),
        user_en=str(data["user_en"]).rstrip("\n"),
        user_fa=str(data["user_fa"]).rstrip("\n"),
    )
