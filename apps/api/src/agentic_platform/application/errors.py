"""Application errors — inbound adapters dịch sang HTTP status."""

from __future__ import annotations


class ApplicationError(Exception):
    code = "INTERNAL"


class NotFoundError(ApplicationError):
    code = "NOT_FOUND"


class InvalidInputError(ApplicationError):
    code = "INVALID_INPUT"


class ConflictError(ApplicationError):
    code = "CONFLICT"


class GitError(ApplicationError):
    code = "WORKTREE_ERROR"


class CodingAgentError(ApplicationError):
    code = "COMMAND_FAILED"


class TestRunError(ApplicationError):
    code = "TEST_FAILED"
