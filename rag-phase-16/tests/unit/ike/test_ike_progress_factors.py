from rag_core.ike.infrastructure.issues_acl import issue_view, recorded_progress
from rag_core.issues.domain.model import Issue, IssueStatus
from rag_core.shared_kernel.identifiers import IssueId, NodeIdentifier


def test_ike_view_uses_factor_progress_without_recorded_value() -> None:
    issue = Issue.create(
        IssueId("AR-ISS-091"), "No recorded progress", NodeIdentifier("N-SW"),
        status=IssueStatus.TRIAGED,
    )
    assert recorded_progress(issue) == 0
    # Executor mapping alone: 0.10 / 0.65 applicable weight → 15%.
    assert recorded_progress(issue, executor_mapped=True) == 15
    assert issue_view(issue, {"AR-ISS-091": ("EXE-01",)}).progress_percent == 15
