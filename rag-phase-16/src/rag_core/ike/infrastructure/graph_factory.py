"""Load optional IKE graph JSON for QA related refs (soft-fail)."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

from rag_core.ike.domain.model import IkeGraph
from rag_core.rag.infrastructure.config import RagSettings
from rag_core.shared_kernel.errors import InvariantError

logger = logging.getLogger(__name__)


def ike_graph_path(settings: RagSettings, repo_root: Path) -> Path:
    return Path(repo_root) / settings.ike.graph_path


def write_ike_graph(graph: IkeGraph, path: Path) -> None:
    """Atomic write of ``IkeGraph.to_dict()`` JSON (temp file + rename)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(graph.to_dict(), ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def load_ike_graph(path: Path) -> IkeGraph:
    """Load and validate an IKE graph JSON file. Raises on missing/invalid input."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"IKE graph file not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise InvariantError("IKE graph root must be a mapping")
    graph = IkeGraph.from_dict(raw)
    problems = graph.validate()
    if problems:
        raise InvariantError("; ".join(problems))
    return graph


def resolve_ike_graph(settings: RagSettings, repo_root: Path) -> IkeGraph | None:
    """Load the configured IKE graph for RelatedRefs. Never raises for missing files."""
    if not settings.qa.related_refs.use_ike:
        return None
    path = ike_graph_path(settings, repo_root)
    try:
        return load_ike_graph(path)
    except (OSError, UnicodeError, json.JSONDecodeError, InvariantError, ValueError) as exc:
        logger.warning(
            "qa.related_refs.use_ike is true but IKE graph at %s could not be loaded "
            "(%s); continuing with documents-only related refs",
            path,
            exc,
        )
        return None
