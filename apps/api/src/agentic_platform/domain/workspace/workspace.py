"""CodeWorkspace context — worktree/branch/changeset metadata."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ChangeType(StrEnum):
    ADDED = "A"
    MODIFIED = "M"
    DELETED = "D"
    RENAMED = "R"


@dataclass(frozen=True)
class Workspace:
    run_id: str
    repository_path: str
    worktree_path: str
    branch_name: str
    base_branch: str


@dataclass(frozen=True)
class FileChange:
    path: str
    change_type: ChangeType


@dataclass(frozen=True)
class ChangeSet:
    files: tuple[FileChange, ...] = ()
    additions: int = 0
    deletions: int = 0

    @property
    def is_empty(self) -> bool:
        return not self.files


@dataclass(frozen=True)
class Artifact:
    run_id: str
    kind: str
    relative_path: str
    mime_type: str = "text/plain"
    sha256: str = ""
    id: str | None = None
    created_at: str | None = None


@dataclass(frozen=True)
class AcceptanceItem:
    """Một acceptance criterion trích từ approved spec, trace qua run."""

    run_id: str
    acceptance_ref: str
    text: str
    implementation_status: str = "pending"  # pending|implemented
    test_status: str = "pending"  # pending|tested|failed
    review_status: str = "pending"  # pending|pass|warning|block
    evidence: tuple[str, ...] = ()
