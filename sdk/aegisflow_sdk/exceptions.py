from typing import Any, Optional


class AegisFlowError(Exception):
    """Base error for the AegisFlow SDK."""


class ActionBlocked(AegisFlowError):
    """Raised when the gateway returns BLOCK for a tool action."""

    def __init__(
        self,
        action_name: str,
        trace_id: str,
        risk_score: int,
        decided_by: str,
        triggered_rules: list[dict[str, Any]],
        summary: str = "",
    ) -> None:
        self.action_name = action_name
        self.trace_id = trace_id
        self.risk_score = risk_score
        self.decided_by = decided_by
        self.triggered_rules = triggered_rules
        self.summary = summary
        rule_names = ", ".join(str(r.get("name", "")) for r in triggered_rules if r.get("name"))
        detail = f" rules=[{rule_names}]" if rule_names else ""
        super().__init__(
            f"Action '{action_name}' blocked by {decided_by} (score={risk_score}, trace={trace_id}){detail}"
        )


class ApprovalPending(AegisFlowError):
    """Raised on PAUSE when pause_mode='raise'."""

    def __init__(
        self,
        action_name: str,
        trace_id: str,
        approval_id: Optional[str],
        summary: str = "",
    ) -> None:
        self.action_name = action_name
        self.trace_id = trace_id
        self.approval_id = approval_id
        self.summary = summary
        super().__init__(
            f"Action '{action_name}' paused awaiting approval (approval_id={approval_id}, trace={trace_id})"
        )


class ActionRejected(AegisFlowError):
    """Raised when a human reviewer rejects a paused action."""

    def __init__(
        self,
        action_name: str,
        trace_id: str,
        approval_id: Optional[str],
        reviewer_note: Optional[str] = None,
    ) -> None:
        self.action_name = action_name
        self.trace_id = trace_id
        self.approval_id = approval_id
        self.reviewer_note = reviewer_note
        note_part = f": {reviewer_note}" if reviewer_note else ""
        super().__init__(
            f"Action '{action_name}' rejected (approval_id={approval_id}, trace={trace_id}){note_part}"
        )


class ApprovalTimeout(AegisFlowError):
    """Raised when waiting for approval or hold release exceeds pause_timeout."""

    def __init__(
        self,
        action_name: str,
        trace_id: str,
        approval_id: Optional[str],
        hold_id: Optional[str],
        timeout_seconds: float,
    ) -> None:
        self.action_name = action_name
        self.trace_id = trace_id
        self.approval_id = approval_id
        self.hold_id = hold_id
        self.timeout_seconds = timeout_seconds
        super().__init__(
            f"Timed out after {timeout_seconds}s waiting for '{action_name}' "
            f"(approval_id={approval_id}, hold_id={hold_id}, trace={trace_id})"
        )


class ActionCancelled(AegisFlowError):
    """Raised when a held irreversible action is cancelled before execution."""

    def __init__(
        self,
        action_name: str,
        trace_id: str,
        approval_id: Optional[str],
        hold_id: Optional[str],
    ) -> None:
        self.action_name = action_name
        self.trace_id = trace_id
        self.approval_id = approval_id
        self.hold_id = hold_id
        super().__init__(
            f"Action '{action_name}' was cancelled in hold queue (hold_id={hold_id}, trace={trace_id})"
        )


class GatewayUnavailable(AegisFlowError):
    """Raised when the gateway is unreachable and fail-open does not permit execution."""

    def __init__(self, action_name: str, reason: str) -> None:
        self.action_name = action_name
        self.reason = reason
        super().__init__(f"AegisFlow gateway unavailable for '{action_name}': {reason}")
