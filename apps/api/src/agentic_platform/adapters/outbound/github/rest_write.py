"""GitHubPrWriteAdapter — GitHubWritePort qua GitHub REST API.

External write DUY NHẤT của platform: tạo pull request. Use case chỉ gọi
adapter này SAU khi human approve (ADR-008); adapter không tự quyết định gì,
chỉ dịch protocol và biến lỗi HTTP thành ApplicationError.
"""

from __future__ import annotations

import os
import re

import httpx

from agentic_platform.application.dto import PullRequestRequest
from agentic_platform.application.errors import ApplicationError, InvalidInputError

_TIMEOUT = 30.0

# https://github.com/owner/repo(.git) | git@github.com:owner/repo(.git)
_REMOTE_RE = re.compile(
    r"(?:github\.com[/:])(?P<owner>[^/]+)/(?P<repo>[^/]+?)(?:\.git)?/?$",
)


def parse_remote_url(remote_url: str) -> tuple[str, str]:
    """→ (owner, repo) từ remote HTTPS hoặc SSH. Raise nếu không phải GitHub."""
    m = _REMOTE_RE.search(remote_url.strip())
    if not m:
        raise InvalidInputError(f"Remote không phải GitHub repository: {remote_url}")
    return m["owner"], m["repo"]


class GitHubPrWriteAdapter:
    def __init__(self, token: str | None = None, base_url: str = "https://api.github.com") -> None:
        self._token = token or os.environ.get("GITHUB_TOKEN")
        self._base_url = base_url.rstrip("/")

    async def create_pull_request(self, request: PullRequestRequest) -> str:
        if not self._token:
            raise ApplicationError(
                "Thiếu GITHUB_TOKEN — tạo PR cần token có scope repo. "
                "Thêm vào apps/api/.env hoặc tắt allow_github_write."
            )
        owner, repo = parse_remote_url(request.remote_url)
        payload = {
            "title": request.title,
            "head": request.head_branch,
            "base": request.base_branch,
            "body": request.body,
        }
        async with httpx.AsyncClient(
            base_url=self._base_url,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self._token}",
                "User-Agent": "agentic-control-plane",
            },
            timeout=_TIMEOUT,
        ) as client:
            try:
                resp = await client.post(f"/repos/{owner}/{repo}/pulls", json=payload)
            except httpx.HTTPError as exc:
                raise ApplicationError(f"GitHub API lỗi mạng khi tạo PR: {exc}") from exc

        if resp.status_code == 401:
            raise ApplicationError("GitHub 401 — GITHUB_TOKEN không hợp lệ hoặc hết hạn")
        if resp.status_code == 403:
            raise ApplicationError("GitHub 403 — token thiếu quyền ghi trên repo này")
        if resp.status_code == 422:
            raise ApplicationError(
                f"GitHub 422 — PR đã tồn tại hoặc branch chưa push? {resp.text[:300]}"
            )
        if resp.status_code >= 400:
            raise ApplicationError(f"GitHub API {resp.status_code}: {resp.text[:300]}")

        url = resp.json().get("html_url")
        if not url:
            raise ApplicationError("GitHub trả response không có html_url")
        return str(url)
