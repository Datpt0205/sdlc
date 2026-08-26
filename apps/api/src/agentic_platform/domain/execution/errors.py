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


class PushRequiresCommitError(ExecutionDomainError):
    def __init__(self) -> None:
        super().__init__("Cannot push: run has no commit yet")


class PullRequestRequiresPushError(ExecutionDomainError):
    def __init__(self) -> None:
        super().__init__("Cannot create pull request: branch has not been pushed")


class ExternalWriteNotAllowedError(ExecutionDomainError):
    def __init__(self) -> None:
        super().__init__("Cannot write to remote: allow_github_write is off")


class SubagentBudgetExceededError(ExecutionDomainError):
    def __init__(self, used: int, budget: int) -> None:
        super().__init__(f"Subagent budget exceeded: used {used}/{budget}")
        self.used = used
        self.budget = budget


class ModelBudgetExceededError(ExecutionDomainError):
    def __init__(self, spent_usd: float, budget_usd: float) -> None:
        super().__init__(f"Model budget exceeded: spent {spent_usd:.4f}/{budget_usd:.4f} USD")
        self.spent_usd = spent_usd
        self.budget_usd = budget_usd


class RuntimeBudgetExceededError(ExecutionDomainError):
    def __init__(self, minutes: int) -> None:
        super().__init__(f"Runtime budget exceeded: {minutes} minutes")
        self.minutes = minutes
