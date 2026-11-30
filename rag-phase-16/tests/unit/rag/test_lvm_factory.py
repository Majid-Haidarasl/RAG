"""LVM ingest wiring from config (fakes only; no live Ollama)."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from rag_core.models.infrastructure.memory import InMemoryModelRegistry
from rag_core.rag.infrastructure.config import (
    IngestionSettings,
    LvmIngestionSettings,
    RagSettings,
)
from rag_core.rag.infrastructure.lvm_factory import resolve_lvm_ingest
from rag_core.rag.infrastructure.ollama import OllamaError, OllamaLvmAdapter
from tests.fakes.models import FakeLvm

pytestmark = pytest.mark.rag

REPO = Path(__file__).resolve().parents[3]
VISION = InMemoryModelRegistry().get("lvm-qwen2.5vl-3b").ollama_name


def _settings(*, enabled: bool) -> RagSettings:
    return RagSettings(
        ingestion=IngestionSettings(
            lvm=LvmIngestionSettings(enabled=enabled, dpi=150, keep_alive="0")
        )
    )


class _ReachableClient:
    """Minimal stand-in for ``OllamaClient`` discovery used by the factory."""

    def __init__(self, names: list[str] | None = None) -> None:
        self._names = names if names is not None else [VISION]

    def model_names(self, timeout: float = 10.0) -> list[str]:
        return list(self._names)


class _UnreachableClient:
    def model_names(self, timeout: float = 10.0) -> list[str]:
        raise OllamaError("connection refused")


def test_resolve_lvm_disabled_returns_no_adapter() -> None:
    wiring = resolve_lvm_ingest(_settings(enabled=False), REPO, client=_ReachableClient())
    assert wiring.enabled is False
    assert wiring.lvm is None
    assert wiring.dpi == 150


def test_resolve_lvm_enabled_and_available(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "rag_core.rag.infrastructure.lvm_factory._lvm_extras_available",
        lambda: True,
    )
    wiring = resolve_lvm_ingest(
        _settings(enabled=True), REPO, client=_ReachableClient()
    )
    assert wiring.enabled is True
    assert isinstance(wiring.lvm, OllamaLvmAdapter)
    assert wiring.lvm.model == VISION
    assert wiring.lvm.keep_alive == "0"
    assert wiring.dpi == 150
    assert "Extract" in wiring.prompt


def test_resolve_lvm_enabled_missing_extra_warns_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        "rag_core.rag.infrastructure.lvm_factory._lvm_extras_available",
        lambda: False,
    )
    with caplog.at_level(logging.WARNING):
        wiring = resolve_lvm_ingest(
            _settings(enabled=True), REPO, client=_ReachableClient()
        )
    assert wiring.enabled is False
    assert wiring.lvm is None
    matches = [r for r in caplog.records if "rag-core[lvm]" in r.getMessage()]
    assert len(matches) == 1


def test_resolve_lvm_enabled_ollama_unreachable_warns_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        "rag_core.rag.infrastructure.lvm_factory._lvm_extras_available",
        lambda: True,
    )
    with caplog.at_level(logging.WARNING):
        wiring = resolve_lvm_ingest(
            _settings(enabled=True), REPO, client=_UnreachableClient()
        )
    assert wiring.enabled is False
    assert wiring.lvm is None
    matches = [
        r
        for r in caplog.records
        if "Ollama is unreachable" in r.getMessage()
    ]
    assert len(matches) == 1


def test_disabled_wiring_does_not_call_lvm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Disabled factory result must not invoke ``LvmPort.read`` during ingest."""
    from rag_core.ingestion.infrastructure.pipeline import ingest_file
    from tests.fixtures.ingestion.builders import write_scanned_pdf

    path = write_scanned_pdf(tmp_path / "en" / "AR-SW-022-scan.pdf")
    fake = FakeLvm("should-not-run")
    wiring = resolve_lvm_ingest(
        _settings(enabled=False), REPO, client=_ReachableClient()
    )
    # Even if a port is present, enabled=False must skip it (factory leaves lvm=None).
    assert wiring.lvm is None
    monkeypatch.setattr(
        "rag_core.ingestion.infrastructure.pipeline.render_pdf_page_png",
        lambda *_a, **_k: b"png",
    )
    doc = ingest_file(
        path,
        repo_root=REPO,
        lvm=fake,
        lvm_enabled=wiring.enabled,
        lvm_prompt=wiring.prompt,
        lvm_dpi=wiring.dpi,
    )
    assert fake.calls == []
    assert any("LVM OCR is deferred" in w for w in doc.warnings)
