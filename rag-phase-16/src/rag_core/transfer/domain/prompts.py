"""Transfer suggestion prompt set (loaded from YAML in infrastructure)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TransferPromptSet:
    prompt_id: str
    version: str
    system_en: str
    system_fa: str
    user_en: str
    user_fa: str
    max_sentences: dict[str, int]
    audience_en: dict[str, str]
    audience_fa: dict[str, str]

    def system(self, language: str) -> str:
        return self.system_fa if language == "fa" else self.system_en

    def user_template(self, language: str) -> str:
        return self.user_fa if language == "fa" else self.user_en

    def audience(self, language: str, level: str) -> str:
        table = self.audience_fa if language == "fa" else self.audience_en
        return table.get(level, level)

    def sentences(self, level: str) -> int:
        return int(self.max_sentences.get(level, 6))

    def render(
        self,
        language: str,
        *,
        facts: str,
        audience: str,
        ids: str,
        sentences: int,
    ) -> tuple[str, str]:
        template = self.user_template(language)
        user = (
            template.replace("{facts}", facts)
            .replace("{audience}", audience)
            .replace("{ids}", ids)
            .replace("{sentences}", str(sentences))
        )
        return self.system(language), user
