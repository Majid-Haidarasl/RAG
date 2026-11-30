"""Load versioned knowledge prompts from ``config/prompts/knowledge/*.yaml``."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from rag_core.shared_kernel.errors import InvariantError


@dataclass(frozen=True)
class EmbeddingDedupPrompt:
    prompt_id: str
    version: str
    system: str


def load_embedding_dedup_prompt(
    directory: Path, prompt_id: str = "knowledge.embedding_dedup"
) -> EmbeddingDedupPrompt:
    directory = Path(directory)
    docs: dict[str, dict] = {}
    for path in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if "id" not in data:
            raise InvariantError(f"{path.name}: missing id")
        docs[data["id"]] = data
    if prompt_id not in docs:
        raise InvariantError(f"prompt {prompt_id} not found in {directory}")
    doc = docs[prompt_id]
    return EmbeddingDedupPrompt(
        prompt_id=doc["id"],
        version=str(doc["version"]),
        system=str(doc.get("system") or "").strip(),
    )
