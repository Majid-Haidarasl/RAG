"""Spec 8.3 central prompt registry (config/prompts/registry.yaml)."""

import logging
from pathlib import Path

import pytest
import yaml

from rag_core.judging.infrastructure.prompt_yaml import load_rubric
from rag_core.models.domain.prompt_registry import (
    CategoryRecord,
    CategoryStatus,
    Citation,
    PlaceholderSyntax,
    PromptCategory,
    PromptRecord,
    assembly_problems,
)
from rag_core.models.infrastructure.prompt_registry_yaml import (
    load_prompt_registry,
    registry_problems,
)
from rag_core.shared_kernel.errors import InvariantError

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = ROOT / "config" / "prompts" / "registry.yaml"


@pytest.fixture(scope="module")
def registry():
    return load_prompt_registry(REGISTRY)


def test_shipped_registry_loads_without_warnings(registry) -> None:
    assert registry.warnings == ()
    assert registry.version == "1.0.0"


def test_every_spec_83_category_is_registered_once(registry) -> None:
    keys = [c.category for c in registry.categories]
    assert sorted(keys) == sorted(PromptCategory)
    assert len(keys) == len(set(keys)) == 12


def test_every_prompt_file_is_in_the_registry(registry) -> None:
    assets = {a.path for a in registry.assets}
    prompts = {p.path for p in registry.prompts}
    files = {str(p.relative_to(ROOT)) for p in (ROOT / "config" / "prompts").rglob("*.yaml")}
    files.discard("config/prompts/registry.yaml")
    assert files == prompts | assets


def test_registry_is_consistent_versions_locked_and_assembly_rules_hold(registry) -> None:
    assert registry_problems(registry, ROOT) == []


def test_versions_come_from_prompt_files(registry) -> None:
    assert registry.prompt("qa.answer").version == "2.0.0"
    assert registry.prompt("judge.qa.strict").version == "2.0.0"
    assert registry.prompt("rfp-feedback-ids").key == "rfp-feedback-ids@2.0"


def test_categories_without_kit_prompt_are_explicit(registry) -> None:
    missing = {c.category.value: c.status for c in registry.without_kit_prompt()}
    assert missing == {
        "issue_decomposition": CategoryStatus.EXTERNAL,
        "subissue_comparison": CategoryStatus.DETERMINISTIC,
        "executor_analysis": CategoryStatus.DETERMINISTIC,
        "research_gap": CategoryStatus.DETERMINISTIC,
        "proposal_evaluation": CategoryStatus.DETERMINISTIC,
    }
    decompose = registry.category("issue_decomposition")
    assert decompose.external_ref.startswith("rag-phase-02/config/prompt-registry.json")
    assert registry.category("managerial_summary").status is CategoryStatus.SHARED


def test_category_prompts_resolve(registry) -> None:
    judge = [p.prompt_id for p in registry.prompts_for("llm_as_judge")]
    assert judge == ["judge.qa", "judge.summary", "judge.qa.strict", "judge.summary.strict"]
    assert all(p.category == "llm_as_judge" for p in registry.prompts_for("llm_as_judge"))
    for category in registry.categories:
        for prompt in registry.prompts_for(category.category):
            assert prompt.category in {category.category.value, "transfer_preparation"}


def test_rubric_links_point_at_real_rubric_kinds(registry) -> None:
    rubric = load_rubric(ROOT / "config" / "prompts" / "judge" / "rubric.yaml")
    kinds = {k for c in rubric.criteria for k, _ in c.guidance}
    for prompt in registry.prompts:
        if prompt.rubric_id:
            assert prompt.rubric_id == rubric.rubric_id
            assert set(prompt.rubric_kinds) <= kinds, prompt.prompt_id


def test_output_format_and_citation_match_prompt_text(registry) -> None:
    for prompt in registry.prompts:
        data = yaml.safe_load((ROOT / prompt.path).read_text(encoding="utf-8"))
        text = "\n".join(v for v in data.values() if isinstance(v, str))
        if prompt.output_format == "json":
            assert "JSON" in text, prompt.prompt_id
        for key in prompt.json_keys:
            assert f'"{key}"' in text, (prompt.prompt_id, key)
        if prompt.citation is Citation.SOURCE_LABELS:
            assert "square brackets" in text and "${refusal_token}" in text
        if prompt.citation is Citation.REQUIRED_IDS:
            assert "REQUIRED IDS" in text
        if prompt.citation is Citation.COPY_IDS:
            assert "identifiers" in text.lower() or "ids to name" in text.lower(), prompt.prompt_id


def test_test_records_exist_and_mention_the_prompt(registry) -> None:
    for prompt in registry.prompts:
        parts = Path(prompt.path).parts  # config/prompts/<dir>/<file>
        markers = (
            prompt.prompt_id,
            "/".join(parts[1:3]),  # prompts/qa
            f'"prompts" / "{parts[2]}"',  # Path(...) / "prompts" / "qa"
            parts[-1],
        )
        assert prompt.tests, prompt.prompt_id
        for record in prompt.tests + prompt.evaluations:
            text = (ROOT / record).read_text(encoding="utf-8")
            assert any(m in text for m in markers), (prompt.prompt_id, record)


def _record(**kwargs: object) -> PromptRecord:
    base: dict[str, object] = {
        "prompt_id": "x",
        "version": "1.0.0",
        "path": "config/prompts/x.yaml",
        "category": "question_answering",
        "task_type": "question_answering",
        "output_format": "text",
        "citation": Citation.NONE,
        "placeholder_syntax": PlaceholderSyntax.TEMPLATE,
        "placeholders": ("question",),
        "template_fields": ("user",),
    }
    base.update(kwargs)
    return PromptRecord(**base)  # type: ignore[arg-type]


def test_assembly_rules_catch_drift() -> None:
    record = _record()
    assert assembly_problems(record, {"user": "Q: ${question}"}) == []
    assert "undeclared context" in assembly_problems(record, {"user": "${question} ${context}"})[0]
    assert "not in text question" in assembly_problems(record, {"user": "no vars"})[0]
    assert "does not render" in " ".join(assembly_problems(record, {"user": "${question} $ 5"}))
    braces = _record(placeholder_syntax=PlaceholderSyntax.BRACES, placeholders=("facts",))
    assert assembly_problems(braces, {"user": "Facts: {facts}"}) == []
    assert assembly_problems(braces, {}) and "missing fields" in assembly_problems(braces, {})[0]


def test_record_and_category_invariants() -> None:
    with pytest.raises(InvariantError, match="output_format"):
        _record(output_format="markdown")
    with pytest.raises(InvariantError, match="rubric"):
        _record(rubric_id="judge.rubric")
    with pytest.raises(InvariantError, match="needs prompts"):
        CategoryRecord(PromptCategory.QUESTION_ANSWERING, CategoryStatus.REGISTERED)
    with pytest.raises(InvariantError, match="external_ref"):
        CategoryRecord(PromptCategory.ISSUE_DECOMPOSITION, CategoryStatus.EXTERNAL)
    with pytest.raises(InvariantError, match="implementation"):
        CategoryRecord(PromptCategory.RESEARCH_GAP, CategoryStatus.DETERMINISTIC)


def test_missing_registry_warns_once_and_is_empty(tmp_path, caplog) -> None:
    with caplog.at_level(logging.WARNING):
        registry = load_prompt_registry(tmp_path / "config" / "prompts" / "registry.yaml")
    assert registry.prompts == () and registry.categories == ()
    assert len(registry.warnings) == 1
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


def test_missing_prompt_file_is_skipped_with_one_warning(tmp_path) -> None:
    folder = tmp_path / "config" / "prompts"
    folder.mkdir(parents=True)
    (folder / "registry.yaml").write_text(
        "registry_version: 1.0.0\n"
        "prompts:\n"
        "  gone:\n"
        "    path: config/prompts/gone.yaml\n"
        "    category: other\n"
        "    output_format: text\n"
        "    citation: none\n"
        "categories:\n"
        "  research_gap: {status: deterministic, implementation: x.py}\n",
        encoding="utf-8",
    )
    registry = load_prompt_registry(folder / "registry.yaml")
    assert registry.prompts == ()
    assert len(registry.warnings) == 1 and "gone" in registry.warnings[0]
    assert registry.category("research_gap").status is CategoryStatus.DETERMINISTIC
    assert registry_problems(registry, tmp_path) == ["research_gap: missing x.py"]
