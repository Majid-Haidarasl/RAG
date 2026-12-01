"""Central prompt registry (spec 8.3) over the versioned ``config/prompts`` YAML.

The prompt texts stay in their own YAML files and their own loaders. The
registry (``config/prompts/registry.yaml``) adds what spec 8.3 asks for:

* **template registry**: one record per prompt file (id, path);
* **versioning**: the version comes from the prompt file; ``content_sha256``
  locks the text, so a wording change without a version bump fails a test;
* **task-type classification**: ``task_type`` and the spec 8.3 ``category``;
* **expected output format** and **citation behaviour**;
* **link to the judge rubric** (rubric id and output kinds);
* **testable assembly rules**: the declared placeholders must equal the ones
  in the text, and rendering with every placeholder filled leaves none;
* **prompt test records**: the unit tests and evaluation documents of each
  prompt.

Each of the twelve spec 8.3 categories has a status. ``registered`` and
``shared`` categories point at prompts in this kit. ``external`` means the
only prompt is in an earlier kit (Phase 2) and is not wired here.
``deterministic`` means the kit does this task with rules and has no prompt.
No prompt wording is invented for those.

Pure domain code: no file access (see ``models/infrastructure``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from string import Template

from rag_core.shared_kernel.errors import InvariantError, NotFoundError

__all__ = [
    "AssetRecord",
    "CategoryRecord",
    "CategoryStatus",
    "Citation",
    "PlaceholderSyntax",
    "PromptCategory",
    "PromptRecord",
    "PromptRegistry",
    "assembly_problems",
    "find_placeholders",
]


class PromptCategory(StrEnum):
    """Spec 8.3 categories (the same keys as the model registry task types)."""

    QUESTION_ANSWERING = "question_answering"
    TECHNICAL_SUMMARY = "technical_summary"
    MANAGERIAL_SUMMARY = "managerial_summary"
    ISSUE_DECOMPOSITION = "issue_decomposition"
    SUBISSUE_COMPARISON = "subissue_comparison"
    EXECUTOR_ANALYSIS = "executor_analysis"
    RESEARCH_GAP = "research_gap"
    TRANSFER_PREPARATION = "transfer_preparation"
    RFP_GENERATION = "rfp_generation"
    PROPOSAL_EVALUATION = "proposal_evaluation"
    FEEDBACK_GENERATION = "feedback_generation"
    LLM_AS_JUDGE = "llm_as_judge"


class CategoryStatus(StrEnum):
    REGISTERED = "registered"  # own prompt(s) in this kit
    SHARED = "shared"  # served by a prompt of another category
    EXTERNAL = "external"  # prompt only in an earlier kit, not wired here
    DETERMINISTIC = "deterministic"  # done by rules; no prompt


class PlaceholderSyntax(StrEnum):
    TEMPLATE = "template"  # string.Template: ${name}
    BRACES = "braces"  # str.replace of {name}
    NONE = "none"


class Citation(StrEnum):
    SOURCE_LABELS = "source_labels"  # [label] of a CONTEXT block after each fact; refusal token
    COPY_IDS = "copy_ids"  # copy given identifiers exactly; add none
    REQUIRED_IDS = "required_ids"  # every REQUIRED ID must appear; ids_used reported
    JUDGED = "judged"  # the judge scores the citation criterion
    NONE = "none"


_TEMPLATE_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_BRACES_RE = re.compile(r"(?<![{$])\{([a-z_][a-z0-9_]*)\}(?!})")


def find_placeholders(text: str, syntax: PlaceholderSyntax) -> frozenset[str]:
    if syntax is PlaceholderSyntax.TEMPLATE:
        return frozenset(_TEMPLATE_RE.findall(text))
    if syntax is PlaceholderSyntax.BRACES:
        return frozenset(_BRACES_RE.findall(text))
    return frozenset()


def _render(text: str, syntax: PlaceholderSyntax, values: dict[str, str]) -> str:
    if syntax is PlaceholderSyntax.TEMPLATE:
        return Template(text).substitute(values)
    if syntax is PlaceholderSyntax.BRACES:
        for key, value in values.items():
            text = text.replace("{" + key + "}", value)
    return text


@dataclass(frozen=True)
class PromptRecord:
    prompt_id: str
    version: str
    path: str
    category: str  # a PromptCategory value, or "other" for kit prompts outside 8.3
    task_type: str
    output_format: str
    citation: Citation
    placeholder_syntax: PlaceholderSyntax
    placeholders: tuple[str, ...] = ()
    template_fields: tuple[str, ...] = ()
    json_keys: tuple[str, ...] = ()
    rubric_id: str = ""
    rubric_kinds: tuple[str, ...] = ()
    content_sha256: str = ""
    tests: tuple[str, ...] = ()
    evaluations: tuple[str, ...] = ()
    note: str = ""

    def __post_init__(self) -> None:
        if not self.prompt_id.strip() or not self.version.strip():
            raise InvariantError("prompt id and version are required")
        if self.output_format not in {"text", "json", "text_or_refusal"}:
            raise InvariantError(
                f"{self.prompt_id}: output_format must be text, json or text_or_refusal"
            )
        if bool(self.rubric_id) != bool(self.rubric_kinds):
            raise InvariantError(f"{self.prompt_id}: rubric id and kinds go together")

    @property
    def key(self) -> str:
        return f"{self.prompt_id}@{self.version}"


@dataclass(frozen=True)
class AssetRecord:
    """A support file next to the prompts (rubric, headings, messages)."""

    asset_id: str
    version: str
    path: str
    role: str


@dataclass(frozen=True)
class CategoryRecord:
    category: PromptCategory
    status: CategoryStatus
    prompts: tuple[str, ...] = ()
    assets: tuple[str, ...] = ()
    implementation: str = ""
    external_ref: str = ""
    note: str = ""

    def __post_init__(self) -> None:
        has_prompts = bool(self.prompts)
        if self.status in {CategoryStatus.REGISTERED, CategoryStatus.SHARED}:
            if not has_prompts:
                raise InvariantError(f"{self.category}: {self.status} needs prompts")
        elif has_prompts:
            raise InvariantError(f"{self.category}: {self.status} cannot list prompts")
        if self.status is CategoryStatus.EXTERNAL and not self.external_ref:
            raise InvariantError(f"{self.category}: external needs external_ref")
        if self.status is CategoryStatus.DETERMINISTIC and not self.implementation:
            raise InvariantError(f"{self.category}: deterministic needs implementation")

    @property
    def has_kit_prompt(self) -> bool:
        return self.status in {CategoryStatus.REGISTERED, CategoryStatus.SHARED}


def assembly_problems(record: PromptRecord, texts: dict[str, str]) -> list[str]:
    """Check the assembly rules on the template fields of one prompt file."""
    problems: list[str] = []
    missing_fields = [f for f in record.template_fields if f not in texts]
    if missing_fields:
        problems.append(f"{record.prompt_id}: missing fields {', '.join(missing_fields)}")
    joined = "\n".join(texts.get(f, "") for f in record.template_fields)
    found = find_placeholders(joined, record.placeholder_syntax)
    declared = frozenset(record.placeholders)
    if found != declared:
        extra = ", ".join(sorted(found - declared)) or "-"
        absent = ", ".join(sorted(declared - found)) or "-"
        problems.append(
            f"{record.prompt_id}: placeholders differ (undeclared {extra}; not in text {absent})"
        )
    sample = {name: f"<{name}>" for name in declared | found}
    for name in record.template_fields:
        text = texts.get(name, "")
        try:
            rendered = _render(text, record.placeholder_syntax, sample)
        except (KeyError, ValueError) as exc:
            problems.append(f"{record.prompt_id}.{name}: does not render ({exc})")
            continue
        left = find_placeholders(rendered, record.placeholder_syntax)
        if left:
            problems.append(f"{record.prompt_id}.{name}: unresolved {', '.join(sorted(left))}")
    return problems


@dataclass(frozen=True)
class PromptRegistry:
    version: str
    prompts: tuple[PromptRecord, ...] = ()
    categories: tuple[CategoryRecord, ...] = ()
    assets: tuple[AssetRecord, ...] = ()
    warnings: tuple[str, ...] = field(default=(), compare=False)

    def prompt(self, prompt_id: str) -> PromptRecord:
        for record in self.prompts:
            if record.prompt_id == prompt_id:
                return record
        raise NotFoundError(f"prompt {prompt_id}")

    def category(self, category: PromptCategory | str) -> CategoryRecord:
        key = PromptCategory(category)
        for record in self.categories:
            if record.category is key:
                return record
        raise NotFoundError(f"prompt category {key}")

    def prompts_for(self, category: PromptCategory | str) -> tuple[PromptRecord, ...]:
        record = self.category(category)
        known = {p.prompt_id: p for p in self.prompts}
        return tuple(known[p] for p in record.prompts if p in known)

    def without_kit_prompt(self) -> tuple[CategoryRecord, ...]:
        """Categories that are external or deterministic (no prompt in this kit)."""
        return tuple(c for c in self.categories if not c.has_kit_prompt)

    def coverage(self) -> dict[str, str]:
        return {c.category.value: c.status.value for c in self.categories}
