"""GitHubRestContextAdapter — GitHubContextPort qua GitHub REST API (P12).

Đọc issue/PR context cho run. Read-only; GITHUB_TOKEN optional (repo public
không cần). Write actions (create PR/comment) là Phase sau và luôn qua
approval (ADR-008); whitelist policy ở ADR-009.
"""

from __future__ import annotations

import os
import re

import httpx

from agentic_platform.application.errors import ApplicationError

_URL_RE = re.compile(
    r"github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/(?P<kind>issues|pull)/(?P<number>\d+)"
)
_TIMEOUT = 20.0
_MAX_BODY = 4000
_MAX_COMMENTS = 5


class GitHubUrlError(ApplicationError):
    code = "MCP_TOOL"


def parse_github_url(url: str) -> tuple[str, str, str, int]:
    """→ (owner, repo, kind[issues|pull], number). Raise nếu không phải issue/PR URL."""
    m = _URL_RE.search(url)
    if not m:
        raise GitHubUrlError(f"Không phải GitHub issue/PR URL: {url}")
    return m["owner"], m["repo"], m["kind"], int(m["number"])


class GitHubRestContextAdapter:
    def __init__(self, token: str | None = None, base_url: str = "https://api.github.com") -> None:
        self._token = token or os.environ.get("GITHUB_TOKEN")
        self._base_url = base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "agentic-control-plane",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    async def fetch_context(self, url: str) -> str:
        owner, repo, kind, number = parse_github_url(url)
        api_kind = "issues" if kind == "issues" else "pulls"
        async with httpx.AsyncClient(
            base_url=self._base_url, headers=self._headers(), timeout=_TIMEOUT
        ) as client:
            item = await self._get_json(client, f"/repos/{owner}/{repo}/{api_kind}/{number}")
            comments = await self._get_json(
                client, f"/repos/{owner}/{repo}/issues/{number}/comments"
            )

        lines = [
            f"# GitHub {'PR' if kind == 'pull' else 'Issue'} #{number} — {item.get('title', '')}",
            f"Repo: {owner}/{repo} · State: {item.get('state', '?')}"
            + (f" · Author: {item.get('user', {}).get('login', '?')}"),
            "",
            (item.get("body") or "(no description)")[:_MAX_BODY],
        ]
        if kind == "pull":
            lines.insert(
                2,
                f"Base: {item.get('base', {}).get('ref', '?')} ← "
                f"Head: {item.get('head', {}).get('ref', '?')} · "
                f"Files: {item.get('changed_files', '?')} · "
                f"+{item.get('additions', '?')}/-{item.get('deletions', '?')}",
            )
        if isinstance(comments, list) and comments:
            lines.append("\n## Comments (mới nhất)")
            for c in comments[-_MAX_COMMENTS:]:
                author = c.get("user", {}).get("login", "?")
                lines.append(f"- **{author}**: {(c.get('body') or '')[:500]}")
        return "\n".join(lines)

    @staticmethod
    async def _get_json(client: httpx.AsyncClient, path: str):
        try:
            resp = await client.get(path)
        except httpx.HTTPError as exc:
            raise ApplicationError(f"GitHub API lỗi mạng: {exc}") from exc
        if resp.status_code == 404:
            raise ApplicationError(f"GitHub 404 (repo private cần GITHUB_TOKEN?): {path}")
        if resp.status_code >= 400:
            raise ApplicationError(f"GitHub API {resp.status_code}: {resp.text[:200]}")
        return resp.json()
