"""Load transfer detail-level rules from YAML (soft-fail to DEFAULT_RULES)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from rag_core.shared_kernel.errors import InvariantError
from rag_core.transfer.domain.levels import (
    DEFAULT_RULES,
    AggregationMode,
    DetailLevelRule,
)
from rag_core.transfer.domain.model import TransferDetailLevel

logger = logging.getLogger(__name__)

_KNOWN_KEYS = frozenset(
    {
        "level",
        "receiving_layer",
        "max_items",
        "max_words",
        "aggregation",
        "include_closed",
        "show_people",
        "show_collaborators",
        "show_documents",
        "max_documents_per_item",
        "show_gaps",
        "show_capacity",
        "show_dependencies",
        "citation_level",
        "required_fields",
    }
)


def _rule_from_mapping(data: dict[str, Any]) -> DetailLevelRule:
    unknown = sorted(set(data) - _KNOWN_KEYS)
    if unknown:
        raise InvariantError(f"unknown detail rule keys: {', '.join(unknown)}")
    required = data.get("required_fields") or ()
    if isinstance(required, str):
        required = (required,)
    return DetailLevelRule(
        level=TransferDetailLevel(data["level"]),
        receiving_layer=int(data["receiving_layer"]),
        max_items=int(data["max_items"]),
        max_words=int(data["max_words"]),
        aggregation=AggregationMode(data["aggregation"]),
        include_closed=bool(data["include_closed"]),
        show_people=bool(data["show_people"]),
        show_collaborators=bool(data["show_collaborators"]),
        show_documents=bool(data["show_documents"]),
        max_documents_per_item=int(data["max_documents_per_item"]),
        show_gaps=str(data["show_gaps"]),
        show_capacity=str(data["show_capacity"]),
        show_dependencies=bool(data["show_dependencies"]),
        citation_level=str(data["citation_level"]),
        required_fields=tuple(str(x) for x in required),
    )


def detail_rules_from_dict(data: dict[str, Any]) -> tuple[DetailLevelRule, ...]:
    if not isinstance(data, dict):
        raise InvariantError("detail rules yaml must be a mapping")
    unknown = sorted(set(data) - {"rules"})
    if unknown:
        raise InvariantError(f"unknown keys in detail rules: {', '.join(unknown)}")
    raw = data.get("rules")
    if not isinstance(raw, list) or not raw:
        raise InvariantError("detail rules yaml needs a non-empty 'rules' list")
    return tuple(_rule_from_mapping(item) for item in raw)


def load_detail_rules(path: Path) -> tuple[DetailLevelRule, ...]:
    """Load rules from ``path``; on missing/invalid file, warn once and use defaults."""
    try:
        with Path(path).open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        if data is None:
            data = {}
        return detail_rules_from_dict(data)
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
            "transfer detail rules at %s could not be loaded (%s); "
            "using built-in DEFAULT_RULES",
            path,
            exc,
        )
        return DEFAULT_RULES
