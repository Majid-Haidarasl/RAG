"""Typed wrapper for the Phase 4 knowledge metadata dict (glossary MetadataRecord)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class MetadataRecord:
    """Immutable view of a validated (or builder-produced) metadata dict."""

    values: Mapping[str, Any]

    def get(self, key: str, default: Any = None) -> Any:
        return self.values.get(key, default)

    def as_dict(self) -> dict[str, Any]:
        return dict(self.values)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> MetadataRecord:
        return cls(dict(data))
