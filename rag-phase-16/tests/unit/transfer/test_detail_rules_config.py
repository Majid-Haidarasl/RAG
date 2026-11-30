"""Load transfer detail rules from YAML (soft-fail to DEFAULT_RULES)."""

from pathlib import Path

import pytest
import yaml

from rag_core.transfer.domain.levels import DEFAULT_RULES, RuleBook
from rag_core.transfer.infrastructure.detail_rules import (
    detail_rules_from_dict,
    load_detail_rules,
)

pytestmark = [pytest.mark.transfer, pytest.mark.transfer_pkg]

ROOT = Path(__file__).resolve().parents[3]


def test_shipped_detail_rules_match_defaults() -> None:
    loaded = load_detail_rules(ROOT / "config" / "transfer" / "detail_rules.yaml")
    assert [(r.receiving_layer, r.level, r.max_words) for r in loaded] == [
        (r.receiving_layer, r.level, r.max_words) for r in DEFAULT_RULES
    ]
    assert RuleBook(loaded).for_layer(0).required_fields == DEFAULT_RULES[0].required_fields


def test_load_detail_rules_missing_file_warns_once_and_falls_back(tmp_path, caplog) -> None:
    missing = tmp_path / "missing.yaml"
    with caplog.at_level("WARNING"):
        rules = load_detail_rules(missing)
    assert rules == DEFAULT_RULES
    assert sum(1 for r in caplog.records if "DEFAULT_RULES" in r.message) == 1


def test_load_detail_rules_invalid_warns_and_falls_back(tmp_path, caplog) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("rules: []\n", encoding="utf-8")
    with caplog.at_level("WARNING"):
        rules = load_detail_rules(bad)
    assert rules == DEFAULT_RULES
    assert len(caplog.records) == 1


def test_load_detail_rules_reads_custom_max_words(tmp_path: Path) -> None:
    payload = yaml.safe_load(
        (ROOT / "config" / "transfer" / "detail_rules.yaml").read_text(encoding="utf-8")
    )
    payload["rules"][2]["max_words"] = 1200
    path = tmp_path / "custom.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    loaded = load_detail_rules(path)
    assert RuleBook(loaded).for_layer(2).max_words == 1200
    assert detail_rules_from_dict(payload)[2].max_words == 1200
