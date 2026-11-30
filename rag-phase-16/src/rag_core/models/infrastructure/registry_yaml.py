"""Load ``config/model-registry.yaml`` into ``ModelRegistryEntry`` (soft-fail)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from rag_core.models.domain.model import (
    PHASE2_BASELINE,
    ModelRegistryEntry,
    ModelRole,
    TaskType,
)
from rag_core.shared_kernel.errors import InvariantError

logger = logging.getLogger(__name__)

# Task-type strings that appear in the shipped 0.3.0 registry but are not on TaskType.
# Skipped silently so the kit file loads with zero warnings.
_SHIPPED_NON_ENUM_TASK_TYPES = frozenset(
    {
        "semantic_retrieval",
        "duplicate_overlap_detection",
        "issue_comparison",
        "subissue_comparison",
        "executor_analysis",
        "research_gap",
        "transfer_preparation",
        "rfp_generation",
        "proposal_evaluation",
        "feedback_generation",
        "layout_interpretation",
        "table_extraction",
        "image_text_reading",
    }
)

_TASK_TYPE_BY_VALUE = {t.value: t for t in TaskType}


def _task_types_from_raw(
    raw: list[Any], *, unknown: list[str]
) -> tuple[TaskType, ...]:
    mapped: list[TaskType] = []
    seen: set[TaskType] = set()
    for item in raw:
        if not isinstance(item, str):
            unknown.append(repr(item))
            continue
        known = _TASK_TYPE_BY_VALUE.get(item)
        if known is not None:
            if known not in seen:
                mapped.append(known)
                seen.add(known)
            continue
        if item in _SHIPPED_NON_ENUM_TASK_TYPES:
            continue
        unknown.append(item)
    return tuple(mapped)


def _limits_from_raw(raw: dict[str, Any]) -> dict[str, object] | None:
    limits: dict[str, object] = {}
    if "max_input_tokens" in raw:
        limits["max_input_tokens"] = raw["max_input_tokens"]
    num_ctx = raw.get("num_ctx_used")
    defaults = raw.get("default_params")
    if isinstance(defaults, dict):
        if num_ctx is None and "num_ctx" in defaults:
            num_ctx = defaults["num_ctx"]
        if "num_predict" in defaults:
            limits["num_predict"] = defaults["num_predict"]
        if "keep_alive" in defaults:
            limits["keep_alive"] = defaults["keep_alive"]
    if num_ctx is not None:
        limits["num_ctx"] = num_ctx
    return limits or None


def _entry_from_mapping(
    raw: dict[str, Any], *, unknown_tasks: list[str]
) -> ModelRegistryEntry:
    model_id = str(raw.get("id") or "").strip()
    ollama_name = str(raw.get("ollama_name") or "").strip()
    try:
        role = ModelRole(str(raw.get("role") or "").strip())
    except ValueError as exc:
        raise InvariantError(f"unknown model role: {raw.get('role')!r}") from exc
    task_raw = raw.get("task_types") or []
    if not isinstance(task_raw, list):
        raise InvariantError(f"model {model_id!r}: task_types must be a list")
    task_types = _task_types_from_raw(task_raw, unknown=unknown_tasks)
    if role is ModelRole.LVM and not task_types:
        task_types = (TaskType.VISUAL_LAYOUT,)
    embedding_dim = raw.get("embedding_dim")
    if embedding_dim is not None and not isinstance(embedding_dim, int):
        raise InvariantError(f"model {model_id!r}: embedding_dim must be an int")
    status = str(raw.get("status") or "selected-baseline")
    notes = str(raw.get("notes") or "")
    return ModelRegistryEntry(
        model_id=model_id,
        role=role,
        ollama_name=ollama_name,
        task_types=task_types,
        embedding_dim=embedding_dim,
        status=status,
        limits=_limits_from_raw(raw),
        notes=notes,
    )


def model_registry_entries_from_dict(data: Any) -> list[ModelRegistryEntry]:
    """Parse a registry mapping; raise ``InvariantError`` on invalid shape."""
    if not isinstance(data, dict):
        raise InvariantError("model registry yaml must be a mapping")
    models = data.get("models")
    if not isinstance(models, list) or not models:
        raise InvariantError("model registry yaml needs a non-empty 'models' list")
    unknown_tasks: list[str] = []
    entries: list[ModelRegistryEntry] = []
    for item in models:
        if not isinstance(item, dict):
            raise InvariantError("each model registry entry must be a mapping")
        entries.append(_entry_from_mapping(item, unknown_tasks=unknown_tasks))
    if unknown_tasks:
        unique = sorted(set(unknown_tasks))
        logger.warning(
            "model registry: skipping unknown task_type value(s): %s",
            ", ".join(unique),
        )
    return entries


def load_model_registry_entries(path: Path) -> list[ModelRegistryEntry]:
    """Load entries from ``path``; on missing/invalid file, warn once and use PHASE2_BASELINE."""
    try:
        with Path(path).open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        if data is None:
            data = {}
        return model_registry_entries_from_dict(data)
    except (
        OSError,
        UnicodeError,
        yaml.YAMLError,
        InvariantError,
        KeyError,
        TypeError,
        ValueError,
    ) as exc:
        logger.warning(
            "model registry at %s could not be loaded (%s); using PHASE2_BASELINE",
            path,
            exc,
        )
        return list(PHASE2_BASELINE)
