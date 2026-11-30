"""Q&A domain errors."""

from __future__ import annotations

from rag_core.shared_kernel.errors import DomainError


class PromoteError(DomainError):
    """Base for answer-promotion failures."""


class NotGroundedError(PromoteError):
    """Answer is not grounded and cannot be promoted."""


class BelowJudgeThresholdError(PromoteError):
    """Judge total is below the configured promote threshold."""

    def __init__(self, message: str, *, judge_total: int, min_judge_total: int, out_of: int) -> None:
        super().__init__(message)
        self.judge_total = judge_total
        self.min_judge_total = min_judge_total
        self.out_of = out_of


class AlreadyPromotedError(PromoteError):
    """This answer already has a promoted knowledge item."""

    def __init__(
        self,
        message: str,
        *,
        document_id: str,
        version: str,
        source_answer_id: str,
    ) -> None:
        super().__init__(message)
        self.document_id = document_id
        self.version = version
        self.source_answer_id = source_answer_id


class AnswerIdMismatchError(PromoteError):
    """Path answer_id does not match the reconstructed answer."""
