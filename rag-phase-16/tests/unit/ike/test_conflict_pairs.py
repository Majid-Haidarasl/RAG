"""Curated conflict-pairs loader: skip unknown ids with a warning, never crash."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from rag_core.ike.infrastructure.conflict_pairs import load_conflict_pairs

pytestmark = [pytest.mark.ike]


def test_load_conflict_pairs_skips_unknown_ids_with_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "conflict-pairs.json"
    path.write_text(
        json.dumps(
            {
                "pairs": [
                    {
                        "source": "AR-HW-012",
                        "target": "AR-HW-015",
                        "note": "contradicting RAM limits",
                    },
                    {
                        "source": "AR-HW-012",
                        "target": "AR-MISSING-999",
                        "note": "unknown target",
                    },
                    {
                        "source": "AR-MISSING-001",
                        "target": "AR-HW-015",
                        "note": "unknown source",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    with caplog.at_level(logging.WARNING, logger="rag_core.ike.infrastructure.conflict_pairs"):
        pairs = load_conflict_pairs(path, known_ids={"AR-HW-012", "AR-HW-015"})
    assert pairs == [("AR-HW-012", "AR-HW-015", "contradicting RAM limits")]
    warnings = [r.message for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert any("AR-MISSING-999" in m for m in warnings)
    assert any("AR-MISSING-001" in m for m in warnings)


def test_load_conflict_pairs_missing_file_is_empty(tmp_path: Path) -> None:
    assert load_conflict_pairs(tmp_path / "missing.json", known_ids={"AR-HW-012"}) == []


def test_shipped_conflict_pairs_empty() -> None:
    root = Path(__file__).resolve().parents[3]
    path = root / "data" / "ike" / "conflict-pairs.json"
    pairs = load_conflict_pairs(path, known_ids={"AR-HW-012", "AR-HW-015"})
    assert pairs == []
