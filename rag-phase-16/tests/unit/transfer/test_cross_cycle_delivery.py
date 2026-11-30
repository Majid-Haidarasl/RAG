"""DeliverLatestPackage falls back to an accepted package from another cycle."""

from dataclasses import replace
from pathlib import Path

import pytest

from rag_core.hierarchy.domain.model import Node, NodeType
from rag_core.shared_kernel.identifiers import NodeIdentifier
from rag_core.shared_kernel.layer import LayerIndex
from rag_core.transfer.application.services import DeliverLatestPackage
from rag_core.transfer.infrastructure.sqlite_store import SqliteTransferStore
from tests.fixtures.armanrayan import board, ceo, seed_organization
from tests.fixtures.transfer.samples import built, team_hw

pytestmark = [pytest.mark.transfer, pytest.mark.transfer_pkg]


def _hardware_org():
    hw = Node(
        NodeIdentifier("N-HW"),
        "Hardware deputy",
        "معاونت سخت‌افزار",
        NodeType.DEPUTY,
        LayerIndex(2),
        NodeIdentifier("N-CEO"),
    )
    rep = Node(
        NodeIdentifier("N-HW-REP"),
        "Repair team",
        "تیم تعمیر",
        NodeType.TEAM,
        LayerIndex(3),
        NodeIdentifier("N-HW"),
        is_leaf=True,
    )
    return seed_organization(board(), ceo(), hw, rep)


def test_cross_cycle_fallback_when_current_cycle_empty(tmp_path: Path) -> None:
    org = _hardware_org()
    with SqliteTransferStore(tmp_path / "t.sqlite") as store:
        older = built(team_hw(), "N-HW", 2).to_record()
        store.save(replace(older, cycle_id="1403-Q1"))
        result = DeliverLatestPackage(store, org).deliver(
            "N-HW", "N-HW-REP", "1403-Q2"
        )
        assert result.revision == 1
        assert result.warning == "cross_cycle_fallback:1403-Q1"
        assert result.content_hash == older.content_hash
