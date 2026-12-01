"""Typed TransferPackage content (spec 10.3): builder, review, ACL, old payloads."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from rag_core.research_gaps.domain.model import Gap
from rag_core.transfer.domain.content import (
    NodeTracking,
    ProjectSummary,
    TrackNote,
    TransferContent,
)
from rag_core.transfer.infrastructure.tracking_acl import (
    build_tracking,
    node_tracking,
    rfp_status,
    with_tracking,
)
from tests.fixtures.projects.samples import project, record, registry
from tests.fixtures.transfer.samples import (
    built,
    ceo,
    deputy,
    draft_for,
    team_hw,
    team_mob,
    team_win,
)

pytestmark = [pytest.mark.transfer, pytest.mark.transfer_pkg]


def _gap(**changes: object) -> Gap:
    base: dict[str, object] = {
        "gap_id": "GAP-RG-001",
        "rule": "RG",
        "kind": "research",
        "severity": "high",
        "subject": "RES-1",
        "title_en": "Open research question",
        "title_fa": "پرسش پژوهشی باز",
        "issue_id": "AR-ISS-024",
        "nodes": ("N-HW",),
    }
    base.update(changes)
    return Gap(**base)  # type: ignore[arg-type]


def test_draft_has_typed_content_from_items() -> None:
    d = draft_for(team_hw(), "N-HW", 2)
    c = d.content
    assert c is not None and d.package.content is c
    assert (c.identity.node_id, c.identity.target_node, c.identity.target_layer) == (
        "N-HW-REP",
        "N-HW",
        2,
    )
    assert c.identity.detail_level == d.detail_level
    assert c.issues and c.issues[0].issue_id == "AR-ISS-024"
    assert set(c.unresolved_issues) == {i.item_id for i in d.items if i.is_open}
    assert c.citations == d.citations
    assert c.executor_note.executors == d.capacity.executors
    assert c.projects == () and c.research_gaps == () and c.judge == ()
    assert d.content_dict()["content"] == c.to_dict()


def test_round_trip_and_tolerant_from_dict() -> None:
    c = draft_for(team_hw(), "N-HW", 2).content
    assert TransferContent.from_dict(c.to_dict()) == c
    data = c.to_dict()
    data["future_key"] = 1
    data.pop("decisions")
    back = TransferContent.from_dict(data)
    assert back.decisions == () and back.issues == c.issues
    assert TransferContent.from_dict({}).identity.node_id == ""


def test_review_adds_judge_notes_and_payload_content() -> None:
    p = built(team_hw(), "N-HW", 2)
    typed = p.transfer_content
    assert typed is not None and len(typed.judge) == 2
    assert {j.language for j in typed.judge} == {"fa", "en"}
    assert all(j.accepted and j.out_of == 20 for j in typed.judge)
    assert p.draft.package.content == typed
    payload = p.to_record().payload
    assert payload["content"]["judge"][0]["judge"] == "rule"
    assert TransferContent.from_payload(payload) == typed


def test_tracking_travels_up_to_l0() -> None:
    tracking = NodeTracking(
        projects=(ProjectSummary("PRJ-1", "Warehouse", "N-HW-REP", "completed", 100),),
        challenges=(TrackNote("CH-1", "challenge", "open", "Supplier delay"),),
    )
    hw = built(replace(team_hw(), tracking=tracking), "N-HW", 2)
    deputy_pkg = built(deputy(), "N-CEO", 1, [hw])
    board = built(ceo(), "N-BRD", 0, [deputy_pkg])
    content = board.transfer_content
    assert board.accepted, board.review.reasons
    assert [p.project_id for p in content.completed_projects] == ["PRJ-1"]
    assert content.challenges[0].record_id == "CH-1"
    assert content.identity.target_layer == 0


def test_merge_keeps_one_copy_per_id() -> None:
    a = NodeTracking(challenges=(TrackNote("CH-1", "challenge", "open", "A"),))
    b = NodeTracking(challenges=(TrackNote("CH-1", "challenge", "open", "B"),))
    assert a.merge(b).challenges == a.challenges


def test_legacy_payload_without_content_still_loads() -> None:
    sw = built(
        deputy("N-SW", "Software deputy"),
        "N-CEO",
        1,
        [built(team_win(), "N-SW", 2), built(team_mob(), "N-SW", 2)],
    )
    payload = sw.to_record().payload
    new = TransferContent.from_payload(payload)
    payload.pop("content")
    old = TransferContent.from_payload(payload)
    # names were not stored before; everything else is rebuilt
    assert old.identity == replace(new.identity, node_name_en="", node_name_fa="")
    assert old.issues == new.issues and old.decisions == new.decisions
    assert old.unresolved_issues == new.unresolved_issues
    assert old.citations == new.citations and old.judge == new.judge
    assert old.projects == ()


def test_tracking_acl_from_registry_gaps_and_rfps() -> None:
    reg = registry(
        record("ACH-1", "achievement", project="PRJ-AZP-118", nodes=()),
        record("RES-1", "research", project="PRJ-AZP-118"),
        record("CH-1", "challenge", nodes=("N-HW",)),
        record("UNS-1", "unsolved_issue", nodes=("N-SW",)),
        projects=(project(status="completed", progress_percent=100, remaining_mtoman=0),),
    )
    rfp = SimpleNamespace(
        identifier="RFP-1",
        owning_node="N-HW",
        proposals=[SimpleNamespace(vendor="V1", weighted=object())],
    )
    status = rfp_status(rfp, ("AR-ISS-024",))  # type: ignore[arg-type]
    assert (status.status, status.proposals) == ("evaluated", ("V1",))
    ceo_t = node_tracking("N-CEO", reg, [_gap()], [status])
    assert ceo_t.projects[0].completed and ceo_t.projects[0].research[0].record_id == "RES-1"
    assert [r.record_id for r in ceo_t.achievements] == ["ACH-1"]
    assert ceo_t.challenges == () and ceo_t.research_gaps == () and ceo_t.rfps == ()
    hw_t = node_tracking("N-HW", reg, [_gap()], [status])
    assert [r.record_id for r in hw_t.challenges] == ["CH-1"]
    assert hw_t.research_gaps[0].gap_id == "GAP-RG-001" and hw_t.rfps == (status,)
    all_t = build_tracking(["N-CEO", "N-SW", "N-LIB"], reg)
    assert all_t["N-SW"].unsolved[0].record_id == "UNS-1" and all_t["N-LIB"].empty
    knowledge = {"N-CEO": ceo(), "N-LIB": ceo()}
    attached = with_tracking(knowledge, {"N-CEO": ceo_t, "N-LIB": NodeTracking()})
    assert attached["N-CEO"].tracking == ceo_t and attached["N-LIB"].tracking is None
