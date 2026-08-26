"""LocalGitAdapter — GitPort qua git CLI. Worktree per run (ADR-003)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from agentic_platform.application.errors import GitError
from agentic_platform.domain.workspace.workspace import (
    ChangeSet,
    ChangeType,
    FileChange,
    Workspace,
)

_CHANGE_TYPES = {
    "A": ChangeType.ADDED,
    "M": ChangeType.MODIFIED,
    "D": ChangeType.DELETED,
    "R": ChangeType.RENAMED,
}


class LocalGitAdapter:
    def __init__(self, worktree_root: str) -> None:
        self._worktree_root = Path(worktree_root)

    def _git(self, cwd: str, *args: str, check: bool = True) -> str:
        try:
            proc = subprocess.run(
                ["git", "-C", cwd, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
        except FileNotFoundError as exc:
            raise GitError("git không có trên PATH") from exc
        except subprocess.TimeoutExpired as exc:
            raise GitError(f"git {' '.join(args)} timeout") from exc
        if check and proc.returncode != 0:
            raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip()[:500]}")
        return proc.stdout

    # ── GitPort ──────────────────────────────────────────────────────

    def validate_repository(self, path: str, base_branch: str) -> None:
        if not Path(path).is_dir():
            raise GitError(f"Repository không tồn tại: {path}")
        inside = self._git(path, "rev-parse", "--is-inside-work-tree").strip()
        if inside != "true":
            raise GitError(f"Không phải git repository: {path}")
        # Path phải là ROOT của repo — nếu .git hỏng/thiếu, git sẽ resolve lên
        # repo CHA (nguy hiểm: agent sẽ thao tác nhầm repo bao ngoài).
        toplevel = self._git(path, "rev-parse", "--show-toplevel").strip()
        if Path(toplevel).resolve() != Path(path).resolve():
            raise GitError(
                f"{path} không phải root của git repository "
                f"(git resolve về: {toplevel}) — repo có thể bị hỏng .git"
            )
        branches = self._git(path, "branch", "--list", base_branch).strip()
        if not branches:
            raise GitError(f"Base branch không tồn tại: {base_branch}")

    def create_worktree(self, repo_path: str, base_branch: str, run_id: str) -> Workspace:
        repo_name = Path(repo_path).name
        short = run_id.split("-")[0]
        branch = f"agent/{short}"
        dest = self._worktree_root / repo_name / short
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            raise GitError(f"Worktree đã tồn tại: {dest}")
        self._git(
            repo_path,
            "worktree",
            "add",
            str(dest),
            "-b",
            branch,
            base_branch,
        )
        return Workspace(
            run_id=run_id,
            repository_path=repo_path,
            worktree_path=str(dest.resolve()),
            branch_name=branch,
            base_branch=base_branch,
        )

    def diff_stats(self, worktree_path: str) -> ChangeSet:
        # bao gồm cả untracked files (agent thường tạo file mới)
        self._git(worktree_path, "add", "-A", "-N", check=False)
        status = self._git(worktree_path, "status", "--porcelain")
        files: list[FileChange] = []
        for line in status.splitlines():
            if len(line) < 4:
                continue
            code = (line[0] if line[0] != " " else line[1]).upper()
            path = line[3:].strip().strip('"')
            if code == "?":
                code = "A"
            files.append(
                FileChange(
                    path=path,
                    change_type=_CHANGE_TYPES.get(code, ChangeType.MODIFIED),
                )
            )
        additions = deletions = 0
        numstat = self._git(worktree_path, "diff", "--numstat", check=False)
        for line in numstat.splitlines():
            m = re.match(r"^(\d+|-)\t(\d+|-)\t", line)
            if m:
                additions += int(m.group(1)) if m.group(1) != "-" else 0
                deletions += int(m.group(2)) if m.group(2) != "-" else 0
        return ChangeSet(files=tuple(files), additions=additions, deletions=deletions)

    def diff_text(self, worktree_path: str) -> str:
        self._git(worktree_path, "add", "-A", "-N", check=False)
        return self._git(worktree_path, "diff", check=False)

    def commit_all(self, worktree_path: str, message: str) -> str:
        self._git(worktree_path, "add", "-A")
        self._git(
            worktree_path,
            "-c",
            "user.name=Agentic Control Plane",
            "-c",
            "user.email=agent@local",
            "commit",
            "-m",
            message,
        )
        return self._git(worktree_path, "rev-parse", "HEAD").strip()

    def remove_worktree(self, repo_path: str, worktree_path: str) -> None:
        self._git(repo_path, "worktree", "remove", "--force", worktree_path, check=False)

    def remote_url(self, worktree_path: str, remote: str = "origin") -> str | None:
        url = self._git(worktree_path, "remote", "get-url", remote, check=False).strip()
        return url or None

    def push_branch(self, worktree_path: str, branch: str, remote: str = "origin") -> None:
        """Push branch lên remote. Không bao giờ --force (ADR-008)."""
        self._git(worktree_path, "push", "--set-upstream", remote, branch)
