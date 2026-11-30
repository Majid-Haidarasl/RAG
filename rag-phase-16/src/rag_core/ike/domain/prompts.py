"""IKE summary prompt set (loaded from YAML in infrastructure)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IkeSummaryPromptSet:
    prompt_id: str
    version: str
    system_en: str
    system_fa: str
    user_en: str
    user_fa: str

    def system(self, language: str) -> str:
        return self.system_fa if language == "fa" else self.system_en

    def user_template(self, language: str) -> str:
        return self.user_fa if language == "fa" else self.user_en

    def render(self, language: str, *, facts: str) -> tuple[str, str]:
        template = self.user_template(language)
        return self.system(language), template.replace("{facts}", facts)
