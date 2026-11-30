"""Domain modules must not import infrastructure loaders."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3] / "src" / "rag_core"


@pytest.mark.hardening
def test_domain_does_not_import_infrastructure() -> None:
    hits: list[str] = []
    for path in ROOT.rglob("*.py"):
        if "/domain/" not in path.as_posix():
            continue
        text = path.read_text(encoding="utf-8")
        for i, line in enumerate(text.splitlines(), start=1):
            stripped = line.lstrip()
            if stripped.startswith("#"):
                continue
            if "from rag_core." in line and ".infrastructure" in line:
                hits.append(f"{path.relative_to(ROOT.parent)}:{i}:{line.strip()}")
            if "import rag_core." in line and ".infrastructure" in line:
                hits.append(f"{path.relative_to(ROOT.parent)}:{i}:{line.strip()}")
    assert hits == []
