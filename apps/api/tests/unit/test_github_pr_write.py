"""Unit — GitHubPrWriteAdapter: parse remote + tạo PR (MockTransport, không network)."""

from __future__ import annotations

import httpx
import pytest

from agentic_platform.adapters.outbound.github import gh_cli_write, rest_write
from agentic_platform.adapters.outbound.github.gh_cli_write import (
    GhCliPrWriteAdapter,
    build_gh_args,
)
from agentic_platform.adapters.outbound.github.rest_write import (
    GitHubPrWriteAdapter,
    parse_remote_url,
)
from agentic_platform.application.dto import PullRequestRequest
from agentic_platform.application.errors import ApplicationError, InvalidInputError

REQUEST = PullRequestRequest(
    remote_url="https://github.com/org/repo.git",
    head_branch="agent/abc123",
    base_branch="main",
    title="Add health endpoint",
    body="evidence",
)


# ── parse remote ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/org/repo.git",
        "https://github.com/org/repo",
        "git@github.com:org/repo.git",
        "https://github.com/org/repo/",
    ],
)
def test_parse_remote_url_variants(url: str) -> None:
    assert parse_remote_url(url) == ("org", "repo")


def test_parse_remote_rejects_non_github() -> None:
    with pytest.raises(InvalidInputError):
        parse_remote_url("https://gitlab.com/org/repo.git")


# ── create PR ────────────────────────────────────────────────────────


async def _create_with(handler, token: str | None = "test-token") -> str:
    adapter = GitHubPrWriteAdapter(token=token)
    real_client = httpx.AsyncClient
    try:
        rest_write.httpx.AsyncClient = lambda **kw: real_client(  # type: ignore[misc]
            transport=httpx.MockTransport(handler), **kw
        )
        return await adapter.create_pull_request(REQUEST)
    finally:
        rest_write.httpx.AsyncClient = real_client  # type: ignore[misc]


async def test_create_pull_request_returns_html_url() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = request.content.decode()
        return httpx.Response(201, json={"html_url": "https://github.com/org/repo/pull/9"})

    url = await _create_with(handler)
    assert url == "https://github.com/org/repo/pull/9"
    assert seen["path"] == "/repos/org/repo/pulls"
    assert "agent/abc123" in seen["body"]
    assert '"base":"main"' in seen["body"].replace(", ", ",").replace(": ", ":")


async def test_missing_token_is_application_error_not_silent() -> None:
    adapter = GitHubPrWriteAdapter(token=None)
    # môi trường CI có thể có GITHUB_TOKEN thật — ép rỗng để test đúng nhánh
    adapter._token = None  # type: ignore[attr-defined]
    with pytest.raises(ApplicationError, match="GITHUB_TOKEN"):
        await adapter.create_pull_request(REQUEST)


async def test_forbidden_is_translated_to_application_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": "Resource not accessible"})

    with pytest.raises(ApplicationError, match="403"):
        await _create_with(handler)


async def test_unprocessable_mentions_existing_pr_hint() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"message": "A pull request already exists"})

    with pytest.raises(ApplicationError, match="422"):
        await _create_with(handler)


# ── gh CLI backend (không cần PAT — gh tự giữ token sau `gh auth login`) ──


def test_gh_args_target_repo_head_and_base() -> None:
    args = build_gh_args(REQUEST, "org", "repo")
    assert args[:2] == ["pr", "create"]
    assert "--repo" in args and args[args.index("--repo") + 1] == "org/repo"
    assert args[args.index("--head") + 1] == "agent/abc123"
    assert args[args.index("--base") + 1] == "main"
    assert args[args.index("--title") + 1] == "Add health endpoint"
    assert "--force" not in args and "--fill" not in args


async def test_gh_missing_binary_gives_actionable_error(monkeypatch) -> None:
    monkeypatch.setattr(gh_cli_write.shutil, "which", lambda _: None)
    with pytest.raises(ApplicationError, match="gh auth login|Không tìm thấy GitHub CLI"):
        await GhCliPrWriteAdapter().create_pull_request(REQUEST)


async def test_gh_not_authenticated_is_translated(monkeypatch) -> None:
    class FakeProc:
        returncode = 1

        async def communicate(self):
            return b"", b"gh: To get started with GitHub CLI, please run: gh auth login"

        def kill(self) -> None: ...

    monkeypatch.setattr(gh_cli_write.shutil, "which", lambda _: "C:/bin/gh.exe")

    async def fake_exec(*args, **kwargs):
        return FakeProc()

    monkeypatch.setattr(gh_cli_write.asyncio, "create_subprocess_exec", fake_exec)
    with pytest.raises(ApplicationError, match="gh auth login"):
        await GhCliPrWriteAdapter().create_pull_request(REQUEST)


async def test_gh_success_returns_pr_url(monkeypatch) -> None:
    class FakeProc:
        returncode = 0

        async def communicate(self):
            return b"https://github.com/org/repo/pull/12\n", b""

        def kill(self) -> None: ...

    monkeypatch.setattr(gh_cli_write.shutil, "which", lambda _: "C:/bin/gh.exe")

    async def fake_exec(*args, **kwargs):
        return FakeProc()

    monkeypatch.setattr(gh_cli_write.asyncio, "create_subprocess_exec", fake_exec)
    url = await GhCliPrWriteAdapter().create_pull_request(REQUEST)
    assert url == "https://github.com/org/repo/pull/12"


# ── chọn backend: có token → REST, không token → gh ──────────────────


def _settings(**kwargs):
    from agentic_platform.infrastructure.config import Settings

    return Settings(**kwargs)


def test_backend_auto_picks_rest_when_token_present() -> None:
    from agentic_platform.infrastructure.composition_root import build_github_write

    adapter = build_github_write(_settings(github_token="ghp_x"))
    assert isinstance(adapter, GitHubPrWriteAdapter)


def test_backend_auto_picks_gh_when_no_token() -> None:
    from agentic_platform.infrastructure.composition_root import build_github_write

    adapter = build_github_write(_settings(github_token=None))
    assert isinstance(adapter, GhCliPrWriteAdapter)


def test_backend_forced_to_gh_ignores_token() -> None:
    from agentic_platform.infrastructure.composition_root import build_github_write

    adapter = build_github_write(_settings(github_token="ghp_x", github_pr_backend="gh"))
    assert isinstance(adapter, GhCliPrWriteAdapter)
