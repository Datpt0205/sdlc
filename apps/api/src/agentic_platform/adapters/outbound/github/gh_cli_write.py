"""GhCliPrWriteAdapter — GitHubWritePort qua GitHub CLI (`gh pr create`).

Vì sao có adapter này: `gh` tự giữ OAuth token riêng (sau `gh auth login`), nên
máy đã login `gh` thì KHÔNG cần tạo Personal Access Token cho control plane.
Đây đúng cách Claude Code tạo PR — nó chạy `gh` chứ không cầm token git.

Vẫn là external write ⇒ chỉ được gọi sau human approval (ADR-008).
"""

from __future__ import annotations

import asyncio
import re
import shutil

from agentic_platform.application.dto import PullRequestRequest
from agentic_platform.application.errors import ApplicationError

from .rest_write import parse_remote_url

_TIMEOUT = 60.0
_PR_URL_RE = re.compile(r"https://[^\s]*/pull/\d+")


def build_gh_args(request: PullRequestRequest, owner: str, repo: str) -> list[str]:
    """Argv cho `gh pr create` — tách riêng để test được mà không chạy gh."""
    return [
        "pr",
        "create",
        "--repo",
        f"{owner}/{repo}",
        "--head",
        request.head_branch,
        "--base",
        request.base_branch,
        "--title",
        request.title,
        "--body",
        request.body,
    ]


class GhCliPrWriteAdapter:
    def __init__(self, gh_bin: str = "gh", timeout_seconds: float = _TIMEOUT) -> None:
        self._gh_bin = gh_bin
        self._timeout = timeout_seconds

    async def create_pull_request(self, request: PullRequestRequest) -> str:
        binary = shutil.which(self._gh_bin)
        if binary is None:
            raise ApplicationError(
                f"Không tìm thấy GitHub CLI ({self._gh_bin}) trên PATH — "
                "cài gh rồi `gh auth login`, hoặc đặt GITHUB_TOKEN để dùng REST."
            )
        owner, repo = parse_remote_url(request.remote_url)
        proc = await asyncio.create_subprocess_exec(
            binary,
            *build_gh_args(request, owner, repo),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=self._timeout)
        except TimeoutError as exc:
            proc.kill()
            raise ApplicationError(f"`gh pr create` timeout sau {self._timeout}s") from exc

        out = stdout.decode("utf-8", errors="replace").strip()
        err = stderr.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            if "auth login" in err or "authentication" in err.lower():
                raise ApplicationError(
                    "gh chưa đăng nhập — chạy `gh auth login` (hoặc đặt GITHUB_TOKEN). "
                    f"Chi tiết: {err[:300]}"
                )
            raise ApplicationError(f"`gh pr create` thất bại: {err[:400] or out[:400]}")

        match = _PR_URL_RE.search(out) or _PR_URL_RE.search(err)
        if not match:
            raise ApplicationError(f"gh không trả URL pull request: {out[:300]}")
        return match.group(0)
