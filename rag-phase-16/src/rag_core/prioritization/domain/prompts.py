"""Prioritization advice prompt set (loaded from YAML in infrastructure)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PrioritizationPromptSet:
    prompt_id: str
    version: str
    system_en: str
    system_fa: str

    def system(self, language: str) -> str:
        return self.system_fa if language == "fa" else self.system_en
