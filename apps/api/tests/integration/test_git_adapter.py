"""Integration — LocalGitAdapter với temp git repo thật."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from agentic_platform.adapters.outbound.git.local_git import LocalGitAdapter
from agentic_platform.application.errors import GitError


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "user.email", "t@t")
    (repo / "app.py").write_text("print('hi')\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init")
    return repo


@pytest.fixture()
def adapter(tmp_path: Path) -> LocalGitAdapter:
    return LocalGitAdapter(str(tmp_path / "worktrees"))


def test_validate_repository_ok(adapter: LocalGitAdapter, repo: Path) -> None:
    adapter.validate_repository(str(repo), "main")


def test_validate_rejects_non_repo(adapter: LocalGitAdapter, tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(GitError):
        adapter.validate_repository(str(plain), "main")


def test_validate_rejects_missing_branch(adapter: LocalGitAdapter, repo: Path) -> None:
    with pytest.raises(GitError):
        adapter.validate_repository(str(repo), "develop")


def test_validate_rejects_subdir_resolving_to_parent_repo(
    adapter: LocalGitAdapter, repo: Path
) -> None:
    """Path không phải repo root (vd .git hỏng) → git resolve lên repo cha.

    Phải bị chặn — nếu không agent sẽ tạo worktree/chạy test trên nhầm repo."""
    sub = repo / "not-a-repo"
    sub.mkdir()
    with pytest.raises(GitError, match="root"):
        adapter.validate_repository(str(sub), "main")


def test_worktree_isolates_changes_from_main_tree(adapter: LocalGitAdapter, repo: Path) -> None:
    ws = adapter.create_worktree(str(repo), "main", "abcd1234-x")
    assert ws.branch_name == "agent/abcd1234"
    wt = Path(ws.worktree_path)
    assert (wt / "app.py").is_file()

    (wt / "app.py").write_text("print('changed')\n", encoding="utf-8")
    (wt / "new_file.py").write_text("x = 1\n", encoding="utf-8")

    changes = adapter.diff_stats(ws.worktree_path)
    paths = {f.path for f in changes.files}
    assert paths == {"app.py", "new_file.py"}
    assert changes.additions >= 1

    # main tree không bị đụng
    assert (repo / "app.py").read_text(encoding="utf-8") == "print('hi')\n"
    assert not (repo / "new_file.py").exists()

    diff = adapter.diff_text(ws.worktree_path)
    assert "changed" in diff


def test_commit_all_creates_commit_on_agent_branch(adapter: LocalGitAdapter, repo: Path) -> None:
    ws = adapter.create_worktree(str(repo), "main", "beef0000-x")
    Path(ws.worktree_path, "feature.py").write_text("f = 1\n", encoding="utf-8")
    sha = adapter.commit_all(ws.worktree_path, "feat: add feature\n\nRun-Id: beef")
    assert len(sha) == 40
    log = subprocess.run(
        ["git", "-C", ws.worktree_path, "log", "--oneline"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "add feature" in log


# ── Remote / push (external write, PLAN.md Phase 5) ──────────────────


def test_remote_url_is_none_without_origin(adapter: LocalGitAdapter, repo: Path) -> None:
    assert adapter.remote_url(str(repo)) is None


def test_push_branch_publishes_agent_branch(
    adapter: LocalGitAdapter, repo: Path, tmp_path: Path
) -> None:
    remote = tmp_path / "remote.git"
    subprocess.run(
        ["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True
    )
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-u", "origin", "main")

    ws = adapter.create_worktree(str(repo), "main", "cafe0000-x")
    Path(ws.worktree_path, "pushed.py").write_text("x = 1\n", encoding="utf-8")
    adapter.commit_all(ws.worktree_path, "feat: pushed")

    assert adapter.remote_url(ws.worktree_path) == str(remote)
    adapter.push_branch(ws.worktree_path, ws.branch_name)

    branches = subprocess.run(
        ["git", "-C", str(remote), "branch", "--list"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert ws.branch_name in branches


def test_push_branch_raises_git_error_without_remote(adapter: LocalGitAdapter, repo: Path) -> None:
    ws = adapter.create_worktree(str(repo), "main", "dead0000-x")
    Path(ws.worktree_path, "x.py").write_text("x = 1\n", encoding="utf-8")
    adapter.commit_all(ws.worktree_path, "feat: x")
    with pytest.raises(GitError):
        adapter.push_branch(ws.worktree_path, ws.branch_name)
