"""Domain errors cho Execution context — framework-independent."""

from __future__ import annotations


class ExecutionDomainError(Exception):
    """Base error của Execution context."""


class InvalidTransitionError(ExecutionDomainError):
    def __init__(self, current: str, target: str) -> None:
        super().__init__(f"Illegal transition: {current} -> {target}")
        self.current = current
        self.target = target


class ApprovalRequiredError(ExecutionDomainError):
    def __init__(self) -> None:
        super().__init__("Cannot enter COMMITTING: approval has not been granted")


class VerificationRequiredError(ExecutionDomainError):
    def __init__(self, target: str) -> None:
        super().__init__(f"Cannot enter {target}: verification has not passed")


class RunImmutableError(ExecutionDomainError):
    def __init__(self, phase: str) -> None:
        super().__init__(f"Run is terminal ({phase}) and immutable")
        self.phase = phase


class RepairBudgetExceededError(ExecutionDomainError):
    def __init__(self, used: int, budget: int) -> None:
        super().__init__(f"Repair budget exceeded: used {used}/{budget}")
        self.used = used
        self.budget = budget
