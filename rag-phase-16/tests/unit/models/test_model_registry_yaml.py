"""Load model registry from YAML (soft-fail to PHASE2_BASELINE; fakes only)."""

from pathlib import Path

import pytest
import yaml

from rag_core.models.domain.model import (
    PHASE2_BASELINE,
    ModelRole,
    TaskType,
)
from rag_core.models.infrastructure.memory import InMemoryModelRegistry
from rag_core.models.infrastructure.registry_yaml import (
    load_model_registry_entries,
    model_registry_entries_from_dict,
)

pytestmark = pytest.mark.models

ROOT = Path(__file__).resolve().parents[3]
SHIPPED = ROOT / "config" / "model-registry.yaml"


def test_shipped_model_registry_loads_three_selected_models() -> None:
    entries = load_model_registry_entries(SHIPPED)
    by_id = {e.model_id: e for e in entries}
    assert set(by_id) == {"emb-bge-m3", "llm-qwen3-8b", "lvm-qwen2.5vl-3b"}

    emb = by_id["emb-bge-m3"]
    assert emb.role is ModelRole.EMBEDDING
    assert emb.ollama_name == "bge-m3:latest"
    assert emb.embedding_dim == 1024
    assert emb.status == "selected-baseline"
    assert emb.task_types == (TaskType.KNOWLEDGE_INDEXING,)
    assert emb.limits == {"max_input_tokens": 8192, "num_ctx": 8192, "keep_alive": "30m"}

    llm = by_id["llm-qwen3-8b"]
    assert llm.role is ModelRole.LLM
    assert llm.ollama_name == "qwen3:8b"
    assert llm.status == "selected-baseline"
    assert llm.task_types == (
        TaskType.QUESTION_ANSWERING,
        TaskType.TECHNICAL_SUMMARY,
        TaskType.MANAGERIAL_SUMMARY,
        TaskType.ISSUE_DECOMPOSITION,
        TaskType.LLM_AS_JUDGE,
    )
    assert llm.limits == {
        "num_ctx": 8192,
        "num_predict": 1024,
        "keep_alive": "30m",
    }

    lvm = by_id["lvm-qwen2.5vl-3b"]
    assert lvm.role is ModelRole.LVM
    assert lvm.ollama_name == "qwen2.5vl:3b"
    assert lvm.status == "selected-baseline-limited"
    assert lvm.task_types == (TaskType.VISUAL_LAYOUT,)
    assert lvm.limits == {
        "num_ctx": 8192,
        "num_predict": 1024,
        "keep_alive": 0,
    }
    assert lvm.notes == ""  # shipped 0.3.0 LVM entry has scope/evaluation, not notes


def test_shipped_model_registry_loads_with_zero_warnings(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("WARNING"):
        entries = load_model_registry_entries(SHIPPED)
    assert len(entries) == 3
    assert caplog.records == []


def test_load_model_registry_missing_file_warns_once_and_falls_back(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    missing = tmp_path / "missing.yaml"
    with caplog.at_level("WARNING"):
        entries = load_model_registry_entries(missing)
    assert [e.model_id for e in entries] == [e.model_id for e in PHASE2_BASELINE]
    assert [e.ollama_name for e in entries] == [e.ollama_name for e in PHASE2_BASELINE]
    assert sum(1 for r in caplog.records if "PHASE2_BASELINE" in r.message) == 1
    assert len(caplog.records) == 1


def test_load_model_registry_invalid_warns_and_falls_back(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("models: []\n", encoding="utf-8")
    with caplog.at_level("WARNING"):
        entries = load_model_registry_entries(bad)
    assert [e.ollama_name for e in entries] == [e.ollama_name for e in PHASE2_BASELINE]
    assert len(caplog.records) == 1
    assert "PHASE2_BASELINE" in caplog.records[0].message


def test_garbage_task_type_skipped_with_one_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "garbage.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "models": [
                    {
                        "id": "emb-bge-m3",
                        "role": "embedding",
                        "ollama_name": "bge-m3:latest",
                        "task_types": ["knowledge_indexing", "not_a_real_task"],
                        "embedding_dim": 1024,
                        "status": "selected-baseline",
                        "notes": "fixture",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with caplog.at_level("WARNING"):
        entries = load_model_registry_entries(path)
    assert entries[0].task_types == (TaskType.KNOWLEDGE_INDEXING,)
    assert len(caplog.records) == 1
    assert "not_a_real_task" in caplog.records[0].message


def test_inmemory_registry_without_path_keeps_phase2_baseline() -> None:
    registry = InMemoryModelRegistry()
    lvm = registry.get("lvm-qwen2.5vl-3b")
    assert lvm.status == "selected-baseline"
    assert lvm.task_types == (TaskType.VISUAL_LAYOUT,)
    assert lvm.limits == {"keep_alive": "0"}
    assert {e.ollama_name for e in registry.list_baseline()} == {
        "bge-m3:latest",
        "qwen3:8b",
        "qwen2.5vl:3b",
    }


def test_inmemory_registry_path_loads_shipped_yaml() -> None:
    registry = InMemoryModelRegistry(path=SHIPPED)
    assert registry.get("lvm-qwen2.5vl-3b").status == "selected-baseline-limited"


def test_lvm_empty_mapped_tasks_keeps_visual_layout() -> None:
    entries = model_registry_entries_from_dict(
        {
            "models": [
                {
                    "id": "lvm-qwen2.5vl-3b",
                    "role": "lvm",
                    "ollama_name": "qwen2.5vl:3b",
                    "task_types": ["layout_interpretation", "table_extraction"],
                    "status": "selected-baseline-limited",
                    "notes": "fixture",
                }
            ]
        }
    )
    assert entries[0].task_types == (TaskType.VISUAL_LAYOUT,)
