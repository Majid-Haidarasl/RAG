"""Load curated IKE conflict pairs (plain knowledge id tuples).

Unknown source/target ids are skipped with one warning each; loading never raises
for bad pairs. A missing file yields an empty list.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection
from pathlib import Path

logger = logging.getLogger(__name__)

ConflictPair = tuple[str, str, str]  # source, target, note


def load_conflict_pairs(
    path: Path,
    known_ids: Collection[str] | None = None,
) -> list[ConflictPair]:
    """Return valid ``(source, target, note)`` pairs from ``conflict-pairs.json``.

    When ``known_ids`` is provided, pairs whose source or target is not in that
    set are logged (one warning per pair) and skipped. Never crashes on bad pairs.
    """
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        logger.warning("conflict-pairs: could not read %s (%s); treating as empty", path, exc)
        return []
    if not isinstance(raw, dict):
        logger.warning("conflict-pairs: root must be a mapping; treating as empty")
        return []
    pairs = raw.get("pairs", [])
    if not isinstance(pairs, list):
        logger.warning("conflict-pairs: 'pairs' must be a list; treating as empty")
        return []
    known = set(known_ids) if known_ids is not None else None
    out: list[ConflictPair] = []
    for i, row in enumerate(pairs):
        if not isinstance(row, dict):
            logger.warning("conflict-pairs: skip non-object pair at index %s", i)
            continue
        source = str(row.get("source") or "").strip()
        target = str(row.get("target") or "").strip()
        note = str(row.get("note") or "sources conflict").strip() or "sources conflict"
        if not source or not target:
            logger.warning(
                "conflict-pairs: skip pair at index %s with empty source/target", i
            )
            continue
        if known is not None and (source not in known or target not in known):
            logger.warning(
                "conflict-pairs: skip unknown id pair %s -> %s", source, target
            )
            continue
        out.append((source, target, note))
    return out


def conflict_pairs_path(root: Path) -> Path:
    return root / "data" / "ike" / "conflict-pairs.json"
