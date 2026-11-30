"""ACL: other contexts' knowledge as ``IssueProfile`` references (spec 12.4).

* projects (``projects`` context ``Project``): names, customer, nodes,
  evidence documents, contract;
* challenges (``TrackRecord`` of kind ``challenge`` or ``unsolved_issue``):
  titles and statements in both languages, nodes, evidence documents;
* prior answers (promoted ``KnowledgeItem`` with an ``AR-ANS-`` id): the chunk
  text of every language version; documents are the ids cited in the text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from rag_core.issues.domain.comparison import IssueProfile
from rag_core.knowledge.domain.model import KnowledgeItem
from rag_core.projects.domain.model import ProjectRegistry, RecordKind

ANSWER_PREFIX = "AR-ANS-"
_DOC_ID = re.compile(r"\bAR-[A-Z]{2,5}-\d{2,4}(?:-\d{2,4})?\b")
CHALLENGE_KINDS = (RecordKind.CHALLENGE, RecordKind.UNSOLVED_ISSUE)


def project_profiles(registry: ProjectRegistry) -> list[IssueProfile]:
    out: list[IssueProfile] = []
    for p in registry.projects:
        out.append(
            IssueProfile.of_reference(
                p.project_id,
                "project",
                (" ".join(x for x in (p.name_en, p.customer) if x), p.name_fa),
                nodes=tuple(dict.fromkeys((p.owner_node, *p.nodes))),
                documents=p.evidence,
                contract=p.contract_ref or None,
                status=p.status.value,
                title=p.name_en,
            )
        )
    return out


def challenge_profiles(registry: ProjectRegistry) -> list[IssueProfile]:
    out: list[IssueProfile] = []
    for kind in CHALLENGE_KINDS:
        for r in registry.records_of(kind):
            out.append(
                IssueProfile.of_reference(
                    r.record_id,
                    "challenge",
                    (
                        " ".join(x for x in (r.title_en, r.statement_en) if x),
                        " ".join(x for x in (r.title_fa, r.statement_fa) if x),
                    ),
                    nodes=r.nodes,
                    documents=r.evidence,
                    status=f"{r.kind.value}:{r.state.value}",
                    title=r.title_en,
                )
            )
    return out


def answer_profiles(items: Iterable[KnowledgeItem]) -> list[IssueProfile]:
    out: list[IssueProfile] = []
    for item in items:
        doc = str(item.document_id)
        if not doc.startswith(ANSWER_PREFIX):
            continue
        texts: list[str] = []
        status = ""
        for version in item.versions:
            texts.append(" ".join(c.text for c in version.chunks))
            status = status or version.status.value
        joined = " ".join(texts)
        cited = tuple(dict.fromkeys(d for d in _DOC_ID.findall(joined) if d != doc))
        out.append(
            IssueProfile.of_reference(
                doc,
                "answer",
                tuple(texts),
                nodes=(str(item.owning_node),),
                documents=cited,
                status=status,
                title=texts[0][:80] if texts else doc,
            )
        )
    return out


def reference_profiles(
    registry: ProjectRegistry | None = None,
    items: Iterable[KnowledgeItem] = (),
) -> list[IssueProfile]:
    refs = answer_profiles(items)
    if registry is not None:
        refs += project_profiles(registry) + challenge_profiles(registry)
    return refs
