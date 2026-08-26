"""Unit tests — P12 GitHub / P13 Figma context adapters + P14 detection + P15 wrapper."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from agentic_platform.adapters.outbound.figma.rest_context import (
    FigmaRestContextAdapter,
    normalize_figma_document,
    parse_figma_url,
)
from agentic_platform.adapters.outbound.github.rest_context import (
    GitHubRestContextAdapter,
    GitHubUrlError,
    parse_github_url,
)
from agentic_platform.adapters.outbound.tests_runner.browser_verifier import (
    has_playwright_setup,
)
from agentic_platform.application.errors import ApplicationError
from agentic_platform.application.events import RunEvent

# ── GitHub URL parsing ───────────────────────────────────────────────


def test_parse_github_issue_url() -> None:
    assert parse_github_url("https://github.com/org/repo/issues/123") == (
        "org",
        "repo",
        "issues",
        123,
    )


def test_parse_github_pr_url() -> None:
    assert parse_github_url("https://github.com/org/repo/pull/7") == ("org", "repo", "pull", 7)


def test_parse_github_rejects_non_issue_url() -> None:
    with pytest.raises(GitHubUrlError):
        parse_github_url("https://github.com/org/repo")


# ── GitHub fetch (MockTransport, không network thật) ─────────────────


def _github_adapter_with(payloads: dict[str, dict | list]) -> GitHubRestContextAdapter:
    def handler(request: httpx.Request) -> httpx.Response:
        body = payloads.get(request.url.path)
        if body is None:
            return httpx.Response(404, json={"message": "Not Found"})
        return httpx.Response(200, json=body)

    adapter = GitHubRestContextAdapter(token="test-token")
    original = adapter.fetch_context

    async def patched(url: str) -> str:
        # inject MockTransport bằng cách monkeypatch AsyncClient qua transport
        from agentic_platform.adapters.outbound.github import rest_context

        real_client = httpx.AsyncClient
        try:
            rest_context.httpx.AsyncClient = lambda **kw: real_client(  # type: ignore[misc]
                transport=httpx.MockTransport(handler), **kw
            )
            return await original(url)
        finally:
            rest_context.httpx.AsyncClient = real_client  # type: ignore[misc]

    adapter.fetch_context = patched  # type: ignore[method-assign]
    return adapter


async def test_github_fetch_formats_issue_markdown() -> None:
    adapter = _github_adapter_with(
        {
            "/repos/org/repo/issues/5": {
                "title": "Bug: health endpoint 500",
                "state": "open",
                "user": {"login": "dev1"},
                "body": "Steps to reproduce...",
            },
            "/repos/org/repo/issues/5/comments": [
                {"user": {"login": "dev2"}, "body": "confirmed on main"}
            ],
        }
    )
    md = await adapter.fetch_context("https://github.com/org/repo/issues/5")
    assert "# GitHub Issue #5 — Bug: health endpoint 500" in md
    assert "Steps to reproduce" in md
    assert "dev2" in md


async def test_github_fetch_404_raises_application_error() -> None:
    adapter = _github_adapter_with({})
    with pytest.raises(ApplicationError, match="404"):
        await adapter.fetch_context("https://github.com/org/private/issues/1")


# ── Figma ────────────────────────────────────────────────────────────


def test_parse_figma_url_with_node_id() -> None:
    key, node = parse_figma_url("https://www.figma.com/design/AbC123xyz/App?node-id=12-34")
    assert key == "AbC123xyz"
    assert node == "12:34"


def test_parse_figma_url_rejects_other_urls() -> None:
    with pytest.raises(ApplicationError):
        parse_figma_url("https://example.com/design/abc")


def test_normalize_figma_document_extracts_frames_and_text() -> None:
    doc = {
        "type": "CANVAS",
        "children": [
            {
                "type": "FRAME",
                "name": "Login",
                "absoluteBoundingBox": {"width": 375.4, "height": 812.0},
                "children": [
                    {"type": "TEXT", "name": "title", "characters": "Welcome back"},
                    {"type": "RECTANGLE", "name": "bg"},
                ],
            }
        ],
    }
    result = normalize_figma_document(doc)
    names = [n["name"] for n in result["nodes"]]
    assert names == ["Login", "title"]
    assert result["nodes"][0]["size"] == [375, 812]
    assert result["nodes"][1]["text"] == "Welcome back"


async def test_figma_without_token_raises_clear_error(monkeypatch) -> None:
    monkeypatch.delenv("FIGMA_TOKEN", raising=False)
    adapter = FigmaRestContextAdapter(token=None)
    with pytest.raises(ApplicationError, match="FIGMA_TOKEN"):
        await adapter.fetch_context("https://figma.com/design/abc123/x")


# ── P14 Playwright detection ─────────────────────────────────────────


def test_playwright_detected_by_config_file(tmp_path: Path) -> None:
    (tmp_path / "playwright.config.ts").write_text("export default {}", encoding="utf-8")
    assert has_playwright_setup(str(tmp_path))


def test_playwright_detected_by_package_json(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps({"devDependencies": {"@playwright/test": "^1.49.0"}}),
        encoding="utf-8",
    )
    assert has_playwright_setup(str(tmp_path))


def test_playwright_not_detected_in_plain_repo(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("x = 1", encoding="utf-8")
    assert not has_playwright_setup(str(tmp_path))


# ── P15 TelemetryEventPublisher forwards ─────────────────────────────


async def test_telemetry_publisher_forwards_and_never_breaks_pipeline() -> None:
    from agentic_platform.infrastructure.telemetry import TelemetryEventPublisher

    class InnerBus:
        def __init__(self) -> None:
            self.published: list[RunEvent] = []

        async def publish(self, event: RunEvent) -> RunEvent:
            self.published.append(event)
            return event

        def subscribe(self, run_id: str, after_sequence: int = 0):
            return "subscribed"

    class BrokenTracer:
        def start_as_current_span(self, name: str):
            raise RuntimeError("otel down")

    inner = InnerBus()
    bus = TelemetryEventPublisher(inner, BrokenTracer())
    ev = RunEvent(run_id="r1", type="run.created")
    result = await bus.publish(ev)  # tracer hỏng vẫn không được raise
    assert result is ev
    assert inner.published == [ev]
    assert bus.subscribe("r1") == "subscribed"


# ── P14: thu thập screenshot/trace thành artifact ────────────────────


def test_collect_browser_evidence_picks_png_and_trace(tmp_path: Path) -> None:
    from agentic_platform.adapters.outbound.tests_runner.browser_verifier import (
        collect_browser_evidence,
    )

    results = tmp_path / "test-results" / "login-should-work"
    results.mkdir(parents=True)
    (results / "test-failed-1.png").write_bytes(b"png")
    (results / "trace.zip").write_bytes(b"zip")
    (results / "stdout.txt").write_text("noise", encoding="utf-8")

    found = collect_browser_evidence(str(tmp_path))
    names = {Path(f).name for f in found}
    assert names == {"test-failed-1.png", "trace.zip"}


def test_collect_browser_evidence_empty_when_no_results(tmp_path: Path) -> None:
    from agentic_platform.adapters.outbound.tests_runner.browser_verifier import (
        collect_browser_evidence,
    )

    assert collect_browser_evidence(str(tmp_path)) == ()


def test_workspace_copy_artifact_and_archive(tmp_path: Path) -> None:
    from agentic_platform.adapters.outbound.filesystem.workspace import LocalRunWorkspace

    spec = tmp_path / "spec.md"
    spec.write_text("# Feature", encoding="utf-8")
    source = tmp_path / "shot.png"
    source.write_bytes(b"png-bytes")

    ws = LocalRunWorkspace(str(tmp_path / "data"))
    ws.ingest_spec("run-1", str(spec))
    copied = ws.copy_artifact("run-1", "artifacts/browser/shot.png", str(source))
    assert Path(copied).read_bytes() == b"png-bytes"

    archived = ws.write_archive("run-1.jsonl", '{"a":1}')
    assert Path(archived).read_text(encoding="utf-8") == '{"a":1}'
    assert "archive" in archived


def test_workspace_rejects_path_escaping_run_dir(tmp_path: Path) -> None:
    from agentic_platform.adapters.outbound.filesystem.workspace import LocalRunWorkspace
    from agentic_platform.application.errors import InvalidInputError

    spec = tmp_path / "spec.md"
    spec.write_text("# Feature", encoding="utf-8")
    ws = LocalRunWorkspace(str(tmp_path / "data"))
    ws.ingest_spec("run-1", str(spec))
    with pytest.raises(InvalidInputError):
        ws.write_artifact("run-1", "../../escaped.txt", "nope")
