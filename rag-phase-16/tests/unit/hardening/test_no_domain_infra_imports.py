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


# ---- layering (AST, catches multi-line and function-local imports) --------------------
import ast

# Kept only so rag-app/api keeps importing build_corpus_records from the old path.
APPLICATION_INFRA_ALLOWLIST = {"rag_core/rag/application/corpus.py"}


def _imports(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            out.append((node.lineno, node.module))
        elif isinstance(node, ast.Import):
            out.extend((node.lineno, a.name) for a in node.names)
    return out


def _layer(module: str) -> str | None:
    parts = module.split(".")
    if parts[0] != "rag_core" or len(parts) < 3:
        return None
    return parts[2] if parts[2] in {"domain", "application", "infrastructure"} else None


def _violations(source_layer: str, forbidden: set[str], allow: set[str]) -> list[str]:
    hits: list[str] = []
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT.parent).as_posix()
        if f"/{source_layer}/" not in rel or rel in allow:
            continue
        for line, module in _imports(path):
            if _layer(module) in forbidden:
                hits.append(f"{rel}:{line}: {module}")
    return hits


@pytest.mark.hardening
def test_domain_imports_no_application_or_infrastructure() -> None:
    assert _violations("domain", {"application", "infrastructure"}, set()) == []


@pytest.mark.hardening
def test_application_imports_no_infrastructure() -> None:
    assert _violations("application", {"infrastructure"}, APPLICATION_INFRA_ALLOWLIST) == []


@pytest.mark.hardening
def test_allowlisted_shim_only_re_exports() -> None:
    path = ROOT / "rag" / "application" / "corpus.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    kinds = {type(n).__name__ for n in tree.body}
    assert kinds <= {"Expr", "ImportFrom", "Assign"}
