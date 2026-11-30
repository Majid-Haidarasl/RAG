"""IKE summaries: digest, facts, templates, LLM prompt and fact check."""

from pathlib import Path

import pytest

from rag_core.ike.application.services import IkeService
from rag_core.ike.domain.summary import digest, facts_lines, summary_prompt
from rag_core.ike.infrastructure.factories import ike_summary_service
from rag_core.ike.infrastructure.prompt_yaml import load_ike_summary_prompts
from rag_core.qa.domain.fact_check import CitedFactValidator
from rag_core.shared_kernel.errors import InvariantError
from tests.fixtures.ike.samples import NAMES, sample_issue, sample_referrals
from tests.fixtures.rag.fakes import FakeChat

pytestmark = [pytest.mark.ike, pytest.mark.ike_model]

PROMPTS = load_ike_summary_prompts(
    Path(__file__).resolve().parents[3] / "config" / "prompts" / "ike"
)
SYSTEM_EN = PROMPTS.system_en
SYSTEM_FA = PROMPTS.system_fa


def _graph():
    return IkeService().build(sample_issue(), sample_referrals())


def test_digest_reads_the_graph_back() -> None:
    d = digest(sample_issue(), _graph())
    assert d.item_ids == ("AR-ISS-050/HW", "AR-ISS-050/WIN", "AR-ISS-050/WEB")
    hw, win, web = d.items
    assert hw.lead == "EX-SAEED-AKBARI" and hw.knowledge == ("AR-HW-012", "AR-HW-015")
    assert win.depends_on == ("AR-ISS-050/HW",)
    assert win.blocked_by == ("AR-ISS-050/HW",)
    assert "AR-HW-012" in hw.supports
    assert (
        web.lead is None
        and web.collaborators == ("EX-YASAMAN-KARAMI",)
        and web.acceptance == "board"
    )
    assert len(d.lacks) == 4
    assert d.relation_counts is not None
    assert d.relation_counts["blocked_by"] == 1
    assert d.relation_counts["supports"] == 8
    assert d.similar_issues == ()
    assert d.conflicts == ()


def test_facts_lines() -> None:
    facts = facts_lines(digest(sample_issue(), _graph()), NAMES)
    assert (
        facts[0]
        == "issue AR-ISS-050: Sample delivery delay | owner N-LIB | status in_progress | progress 40%"
    )
    assert facts[1] == "sub-issues: AR-ISS-050/HW, AR-ISS-050/WIN, AR-ISS-050/WEB"
    hw = next(f for f in facts if f.startswith("sub-issue AR-ISS-050/HW"))
    assert "lead Saeed Akbari" in hw and "acceptance team_owner:N-HW-REP" in hw
    assert any(f.startswith("knowledge lack AR-ISS-050/WEB: AR-RFP-025") for f in facts)


@pytest.mark.parametrize("language", ["fa", "en"])
def test_template_summaries_are_grounded_and_cover_every_subissue(
    language: str,
) -> None:
    summary = ike_summary_service(CitedFactValidator()).template(
        sample_issue(), _graph(), NAMES, language
    )
    assert summary.source == "template" and summary.language == language
    assert summary.check.grounded, summary.check.unsupported
    assert summary.check.coverage == "3/3"
    assert summary.check.claims > 0


def test_persian_template_uses_persian_names_and_statuses() -> None:
    text = (
        ike_summary_service(CitedFactValidator())
        .template(sample_issue(), _graph(), NAMES, "fa")
        .text
    )
    assert NAMES["EX-SAEED-AKBARI"][1] in text
    assert "مسدود" in text and "AR-ISS-050/WIN" in text and "40٪" in text


def test_prompt_carries_facts_and_language() -> None:
    facts = ["issue AR-ISS-050: x | owner N-LIB"]
    system, user = summary_prompt(facts, "fa", PROMPTS)
    assert system == SYSTEM_FA and facts[0] in user
    system, user = summary_prompt(facts, "en", PROMPTS)
    assert system == SYSTEM_EN and "Mention every sub-issue id" in user


def test_llm_summary_grounded() -> None:
    reply = (
        "AR-ISS-050 is in progress at 40%. AR-ISS-050/HW is led by Saeed Akbari at N-HW-REP; "
        "AR-ISS-050/WIN waits for AR-ISS-050/HW; AR-ISS-050/WEB has no lead and lacks AR-RFP-025."
    )
    chat = FakeChat(reply=reply)
    summary = ike_summary_service(CitedFactValidator(), chat).generate(
        sample_issue(), _graph(), NAMES, "en"
    )
    assert (
        summary.source == "llm"
        and summary.check.grounded
        and summary.check.coverage == "3/3"
    )
    system, user = chat.calls[0]
    assert system == SYSTEM_EN and "sub-issue AR-ISS-050/HW" in user


def test_llm_summary_with_invented_facts_is_not_grounded() -> None:
    chat = FakeChat(reply="AR-ISS-050/HW needs 12 more days and AR-HW-099.")
    summary = ike_summary_service(CitedFactValidator(), chat).generate(
        sample_issue(), _graph(), NAMES, "fa"
    )
    assert not summary.check.grounded
    assert (
        "12" in summary.check.unsupported and "AR-HW-099" in summary.check.unsupported
    )
    assert summary.check.coverage == "1/3"
    assert summary.to_dict()["check"]["grounded"] is False  # type: ignore[index]


def test_llm_summary_needs_a_chat_model_and_a_known_language() -> None:
    service = ike_summary_service(CitedFactValidator())
    with pytest.raises(InvariantError, match="chat model"):
        service.generate(sample_issue(), _graph(), NAMES, "en")
    with pytest.raises(InvariantError, match="language"):
        service.template(sample_issue(), _graph(), NAMES, "de")
