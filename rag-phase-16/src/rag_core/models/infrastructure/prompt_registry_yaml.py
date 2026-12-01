"""Load ``config/prompts/registry.yaml`` into a ``PromptRegistry`` (soft-fail).

The version of each prompt is read from its own YAML file. A missing or
unreadable registry gives an empty registry and one warning. A missing or
unreadable prompt file drops that record with one warning; the rest loads.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

import yaml

from rag_core.models.domain.prompt_registry import (
    AssetRecord,
    CategoryRecord,
    CategoryStatus,
    Citation,
    PlaceholderSyntax,
    PromptCategory,
    PromptRecord,
    PromptRegistry,
    assembly_problems,
)
from rag_core.shared_kernel.errors import InvariantError

logger = logging.getLogger(__name__)

REGISTRY_PATH = Path("config/prompts/registry.yaml")


def file_sha256(path: Path) -> str:
    text = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise InvariantError(f"{path}: not a mapping")
    return data


def _tuple(value: Any) -> tuple[str, ...]:
    return tuple(str(v) for v in value or ())


def _prompt(prompt_id: str, raw: dict[str, Any], root: Path) -> PromptRecord:
    path = str(raw["path"])
    data = _read_yaml(root / path)
    if str(data.get("id")) != prompt_id:
        raise InvariantError(f"{path}: id {data.get('id')!r} is not {prompt_id!r}")
    placeholders = raw.get("placeholders") or {}
    rubric = raw.get("rubric") or {}
    return PromptRecord(
        prompt_id=prompt_id,
        version=str(data.get("version", "")),
        path=path,
        category=str(raw["category"]),
        task_type=str(data.get("task_type") or raw["category"]),
        output_format=str(raw["output_format"]),
        citation=Citation(str(raw["citation"])),
        placeholder_syntax=PlaceholderSyntax(str(placeholders.get("syntax", "none"))),
        placeholders=_tuple(placeholders.get("names")),
        template_fields=_tuple(placeholders.get("fields")),
        json_keys=_tuple(raw.get("json_keys")),
        rubric_id=str(rubric.get("id", "")),
        rubric_kinds=_tuple(rubric.get("kinds")),
        content_sha256=str(raw.get("content_sha256", "")),
        tests=_tuple(raw.get("tests")),
        evaluations=_tuple(raw.get("evaluations")),
        note=" ".join(str(raw.get("note", "")).split()),
    )


def _category(key: str, raw: dict[str, Any]) -> CategoryRecord:
    return CategoryRecord(
        category=PromptCategory(key),
        status=CategoryStatus(str(raw["status"])),
        prompts=_tuple(raw.get("prompts")),
        assets=_tuple(raw.get("assets")),
        implementation=str(raw.get("implementation", "")),
        external_ref=str(raw.get("external_ref", "")),
        note=" ".join(str(raw.get("note", "")).split()),
    )


def load_prompt_registry(
    path: Path = REGISTRY_PATH, *, root: Path | None = None
) -> PromptRegistry:
    """``root`` is the kit folder the registry paths are relative to (default: two levels up)."""
    path = Path(path)
    base = root if root is not None else path.resolve().parent.parent.parent
    warnings: list[str] = []
    try:
        data = _read_yaml(path)
    except (OSError, yaml.YAMLError, InvariantError) as exc:
        message = f"prompt registry not loaded ({path}): {exc}"
        logger.warning(message)
        return PromptRegistry(version="", warnings=(message,))
    prompts: list[PromptRecord] = []
    for prompt_id, raw in (data.get("prompts") or {}).items():
        try:
            prompts.append(_prompt(str(prompt_id), raw, base))
        except (OSError, KeyError, ValueError, yaml.YAMLError, InvariantError) as exc:
            message = f"prompt {prompt_id} skipped: {exc}"
            logger.warning(message)
            warnings.append(message)
    categories: list[CategoryRecord] = []
    for key, raw in (data.get("categories") or {}).items():
        try:
            categories.append(_category(str(key), raw))
        except (KeyError, ValueError, InvariantError) as exc:
            message = f"prompt category {key} skipped: {exc}"
            logger.warning(message)
            warnings.append(message)
    assets: list[AssetRecord] = []
    for asset_id, raw in (data.get("assets") or {}).items():
        try:
            asset = _read_yaml(base / str(raw["path"]))
            assets.append(
                AssetRecord(str(asset_id), str(asset.get("version", "")), str(raw["path"]), str(raw.get("role", "")))
            )
        except (OSError, KeyError, yaml.YAMLError, InvariantError) as exc:
            message = f"prompt asset {asset_id} skipped: {exc}"
            logger.warning(message)
            warnings.append(message)
    return PromptRegistry(
        version=str(data.get("registry_version", "")),
        prompts=tuple(prompts),
        categories=tuple(categories),
        assets=tuple(assets),
        warnings=tuple(warnings),
    )


def prompt_texts(record: PromptRecord, root: Path) -> dict[str, str]:
    data = _read_yaml(root / record.path)
    return {k: v for k, v in data.items() if isinstance(v, str)}


def registry_problems(registry: PromptRegistry, root: Path) -> list[str]:
    """Version lock, assembly rules and cross-references; empty list when consistent."""
    problems: list[str] = []
    for record in registry.prompts:
        if file_sha256(root / record.path) != record.content_sha256:
            problems.append(
                f"{record.prompt_id}: text changed; bump its version and update content_sha256"
            )
        problems.extend(assembly_problems(record, prompt_texts(record, root)))
    known = {p.prompt_id for p in registry.prompts}
    asset_ids = {a.asset_id for a in registry.assets}
    for category in registry.categories:
        problems.extend(
            f"{category.category}: unknown prompt {p}" for p in category.prompts if p not in known
        )
        problems.extend(
            f"{category.category}: unknown asset {a}" for a in category.assets if a not in asset_ids
        )
        if category.implementation and not (root / category.implementation).is_file():
            problems.append(f"{category.category}: missing {category.implementation}")
    return problems
