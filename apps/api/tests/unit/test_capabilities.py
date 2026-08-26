"""Unit — catalog skill/subagent/MCP: liệt kê, chọn, materialize, upload."""

from __future__ import annotations

import io
import json
import os
import zipfile
from pathlib import Path

import pytest

from agentic_platform.adapters.outbound.capabilities.claude_dir_catalog import (
    ClaudeDirCapabilityCatalog,
    parse_frontmatter,
    validate_capability_name,
)
from agentic_platform.adapters.outbound.claude_code.cli_adapter import build_claude_args
from agentic_platform.application.dto import CapabilitySelection, CodingExecutionRequest
from agentic_platform.application.errors import InvalidInputError

SKILL_MD = """---
name: verify-change
description: Chuỗi verification chuẩn sau khi sửa code.
---

# verify-change
Chạy pytest rồi ruff.
"""

AGENT_MD = """---
name: codebase-explorer
description: Read-only explorer.
tools: Read, Glob, Grep
---

Explore only.
"""

MCP_JSON = {
    "mcpServers": {
        "github": {
            "type": "http",
            "url": "https://api.githubcopilot.com/mcp/",
            "headers": {"Authorization": "Bearer ${GITHUB_TOKEN}"},
        },
        "figma": {"type": "http", "url": "https://mcp.figma.com/mcp"},
    }
}


@pytest.fixture()
def catalog(tmp_path: Path) -> ClaudeDirCapabilityCatalog:
    claude = tmp_path / ".claude"
    (claude / "skills" / "verify-change").mkdir(parents=True)
    (claude / "skills" / "verify-change" / "SKILL.md").write_text(SKILL_MD, encoding="utf-8")
    (claude / "agents").mkdir(parents=True)
    (claude / "agents" / "codebase-explorer.md").write_text(AGENT_MD, encoding="utf-8")
    mcp = tmp_path / ".mcp.json"
    mcp.write_text(json.dumps(MCP_JSON), encoding="utf-8")
    return ClaudeDirCapabilityCatalog(
        claude_dir=str(claude), mcp_config_path=str(mcp), runs_dir=str(tmp_path / "runs")
    )


# ── frontmatter / tên ────────────────────────────────────────────────


def test_parse_frontmatter_reads_name_and_description() -> None:
    meta = parse_frontmatter(SKILL_MD)
    assert meta is not None
    assert meta.name == "verify-change"
    assert "verification" in meta.description


def test_parse_frontmatter_returns_none_without_block() -> None:
    assert parse_frontmatter("# chỉ là markdown") is None


@pytest.mark.parametrize("bad", ["../evil", "Skill Name", "a" * 60, "", "skills/x"])
def test_validate_capability_name_rejects_unsafe(bad: str) -> None:
    with pytest.raises(InvalidInputError):
        validate_capability_name(bad)


# ── liệt kê catalog ──────────────────────────────────────────────────


def test_list_all_reads_skills_agents_and_mcp(catalog: ClaudeDirCapabilityCatalog) -> None:
    items = {(c.kind, c.name): c for c in catalog.list_all()}
    assert ("skill", "verify-change") in items
    assert ("agent", "codebase-explorer") in items
    assert ("mcp_server", "github") in items
    assert ("mcp_server", "figma") in items


def test_mcp_reports_env_var_name_not_value(catalog: ClaudeDirCapabilityCatalog) -> None:
    github = next(c for c in catalog.list_all() if c.name == "github")
    assert github.requires_env == ("GITHUB_TOKEN",)
    figma = next(c for c in catalog.list_all() if c.name == "figma")
    assert figma.requires_env == ()


def test_empty_catalog_is_not_an_error(tmp_path: Path) -> None:
    empty = ClaudeDirCapabilityCatalog(
        claude_dir=str(tmp_path / "nope"),
        mcp_config_path=str(tmp_path / "nope.json"),
        runs_dir=str(tmp_path / "runs"),
    )
    assert empty.list_all() == []


# ── validate lựa chọn ────────────────────────────────────────────────


def test_validate_accepts_known_names(catalog: ClaudeDirCapabilityCatalog) -> None:
    catalog.validate(
        CapabilitySelection(
            skills=("verify-change",), agents=("codebase-explorer",), mcp_servers=("github",)
        )
    )


def test_validate_rejects_unknown_skill(catalog: ClaudeDirCapabilityCatalog) -> None:
    with pytest.raises(InvalidInputError, match="không có trong catalog"):
        catalog.validate(CapabilitySelection(skills=("khong-ton-tai",)))


def test_validate_rejects_path_traversal(catalog: ClaudeDirCapabilityCatalog) -> None:
    with pytest.raises(InvalidInputError):
        catalog.validate(CapabilitySelection(skills=("../../etc/passwd",)))


# ── materialize bundle ───────────────────────────────────────────────


def test_build_bundle_creates_plugin_outside_worktree(
    catalog: ClaudeDirCapabilityCatalog, tmp_path: Path
) -> None:
    bundle = catalog.build_bundle(
        "run-1",
        CapabilitySelection(
            skills=("verify-change",), agents=("codebase-explorer",), mcp_servers=("github",)
        ),
    )
    plugin = Path(bundle.plugin_dir or "")
    manifest = json.loads((plugin / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"].startswith("agentic-run-")
    assert (plugin / "skills" / "verify-change" / "SKILL.md").is_file()
    assert (plugin / "agents" / "codebase-explorer.md").is_file()
    # Bundle phải nằm trong run workspace, KHÔNG nằm trong worktree của repo đích
    assert (tmp_path / "runs") in plugin.parents


def test_build_bundle_filters_mcp_servers(catalog: ClaudeDirCapabilityCatalog) -> None:
    bundle = catalog.build_bundle("run-1", CapabilitySelection(mcp_servers=("figma",)))
    config = json.loads(Path(bundle.mcp_config_path or "").read_text(encoding="utf-8"))
    assert list(config["mcpServers"]) == ["figma"]
    assert bundle.plugin_dir is None, "không chọn skill/agent thì không cần plugin"


def test_build_bundle_reports_missing_env_names_only(
    catalog: ClaudeDirCapabilityCatalog,
) -> None:
    bundle = catalog.build_bundle("run-1", CapabilitySelection(mcp_servers=("github",)))
    assert bundle.missing_env == ("GITHUB_TOKEN",)
    raw = Path(bundle.mcp_config_path or "").read_text(encoding="utf-8")
    assert "${GITHUB_TOKEN}" in raw, "giữ nguyên placeholder, không expand secret vào file"


def test_empty_selection_gives_empty_bundle(catalog: ClaudeDirCapabilityCatalog) -> None:
    bundle = catalog.build_bundle("run-1", CapabilitySelection())
    assert bundle.is_empty


def test_rebuild_bundle_is_idempotent(catalog: ClaudeDirCapabilityCatalog) -> None:
    first = catalog.build_bundle("run-1", CapabilitySelection(skills=("verify-change",)))
    second = catalog.build_bundle("run-1", CapabilitySelection(skills=("verify-change",)))
    assert first.plugin_dir == second.plugin_dir
    assert Path(second.plugin_dir or "", "skills", "verify-change", "SKILL.md").is_file()


# ── cờ CLI ───────────────────────────────────────────────────────────


def _request(**kwargs) -> CodingExecutionRequest:
    defaults = dict(run_id="r1", worktree_path="C:/wt", spec_markdown="# spec", task_prompt="do")
    defaults.update(kwargs)
    return CodingExecutionRequest(**defaults)


def test_claude_args_without_capabilities_have_no_extra_flags() -> None:
    args = build_claude_args("claude", _request())
    assert "--plugin-dir" not in args
    assert "--mcp-config" not in args
    assert "--strict-mcp-config" not in args


def test_claude_args_carry_plugin_and_mcp() -> None:
    args = build_claude_args(
        "claude",
        _request(plugin_dir="C:/data/runs/r1/capabilities/plugin", mcp_config_path="C:/m.json"),
    )
    assert args[args.index("--plugin-dir") + 1] == "C:/data/runs/r1/capabilities/plugin"
    assert args[args.index("--mcp-config") + 1] == "C:/m.json"
    assert "--strict-mcp-config" in args, "chỉ dùng MCP server ta đưa vào"


def test_claude_args_keep_worktree_permission_mode() -> None:
    args = build_claude_args("claude", _request())
    assert args[args.index("--permission-mode") + 1] == "acceptEdits"
    assert "--dangerously-skip-permissions" not in args


# ── upload skill / agent ─────────────────────────────────────────────


def test_install_markdown_skill(catalog: ClaudeDirCapabilityCatalog, tmp_path: Path) -> None:
    content = SKILL_MD.replace("verify-change", "my-skill").encode("utf-8")
    info = catalog.install("skill", "my-skill.md", content, overwrite=False)
    assert info.name == "my-skill"
    assert (tmp_path / ".claude" / "skills" / "my-skill" / "SKILL.md").is_file()
    assert any(c.name == "my-skill" for c in catalog.list_all())


def test_install_agent_markdown(catalog: ClaudeDirCapabilityCatalog, tmp_path: Path) -> None:
    content = AGENT_MD.replace("codebase-explorer", "my-agent").encode("utf-8")
    info = catalog.install("agent", "my-agent.md", content, overwrite=False)
    assert info.kind == "agent"
    assert (tmp_path / ".claude" / "agents" / "my-agent.md").is_file()


def test_install_rejects_missing_frontmatter(catalog: ClaudeDirCapabilityCatalog) -> None:
    with pytest.raises(InvalidInputError, match="frontmatter"):
        catalog.install("skill", "x.md", b"# no frontmatter", overwrite=False)


def test_install_rejects_missing_description(catalog: ClaudeDirCapabilityCatalog) -> None:
    with pytest.raises(InvalidInputError, match="description"):
        catalog.install("skill", "x.md", b"---\nname: x\n---\n\nbody", overwrite=False)


def test_install_refuses_silent_overwrite(catalog: ClaudeDirCapabilityCatalog) -> None:
    with pytest.raises(InvalidInputError, match="đã có"):
        catalog.install("skill", "verify-change.md", SKILL_MD.encode("utf-8"), overwrite=False)


def test_install_overwrite_when_explicit(catalog: ClaudeDirCapabilityCatalog) -> None:
    updated = SKILL_MD.replace("Chạy pytest rồi ruff.", "Bản mới.")
    info = catalog.install("skill", "verify-change.md", updated.encode("utf-8"), overwrite=True)
    assert Path(info.source_path, "SKILL.md").read_text(encoding="utf-8").endswith("Bản mới.\n")


def test_install_rejects_unknown_extension(catalog: ClaudeDirCapabilityCatalog) -> None:
    with pytest.raises(InvalidInputError, match=".md hoặc .zip"):
        catalog.install("skill", "evil.exe", b"MZ", overwrite=False)


def test_install_rejects_oversized_upload(catalog: ClaudeDirCapabilityCatalog) -> None:
    with pytest.raises(InvalidInputError, match="quá lớn"):
        catalog.install("skill", "big.md", b"x" * 1_000_001, overwrite=False)


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_install_zip_skill_with_extra_files(
    catalog: ClaudeDirCapabilityCatalog, tmp_path: Path
) -> None:
    payload = _zip_bytes(
        {
            "my-zip-skill/SKILL.md": SKILL_MD.replace("verify-change", "my-zip-skill").encode(),
            "my-zip-skill/reference.md": b"# tham khao",
        }
    )
    info = catalog.install("skill", "skill.zip", payload, overwrite=False)
    assert info.name == "my-zip-skill"
    root = tmp_path / ".claude" / "skills" / "my-zip-skill"
    assert (root / "SKILL.md").is_file()
    assert (root / "reference.md").read_bytes() == b"# tham khao"


def test_install_zip_rejects_zip_slip(catalog: ClaudeDirCapabilityCatalog) -> None:
    payload = _zip_bytes({"../../evil.md": b"pwned"})
    with pytest.raises(InvalidInputError, match="không hợp lệ"):
        catalog.install("skill", "evil.zip", payload, overwrite=False)


def test_install_zip_requires_skill_md(catalog: ClaudeDirCapabilityCatalog) -> None:
    payload = _zip_bytes({"folder/readme.md": b"# nothing"})
    with pytest.raises(InvalidInputError, match="SKILL.md"):
        catalog.install("skill", "x.zip", payload, overwrite=False)


def test_install_zip_rejects_too_many_members(catalog: ClaudeDirCapabilityCatalog) -> None:
    payload = _zip_bytes({f"s/f{i}.txt": b"x" for i in range(201)})
    with pytest.raises(InvalidInputError, match="quá nhiều file"):
        catalog.install("skill", "x.zip", payload, overwrite=False)


def test_install_agent_rejects_zip(catalog: ClaudeDirCapabilityCatalog) -> None:
    with pytest.raises(InvalidInputError, match="agent dùng một file .md"):
        catalog.install("agent", "a.zip", _zip_bytes({"a/SKILL.md": SKILL_MD.encode()}), False)


# ── Secret từ .env phải tới được tiến trình con (MCP expand ${VAR}) ──


def test_secrets_are_exported_to_process_env(monkeypatch) -> None:
    from agentic_platform.infrastructure.composition_root import (
        export_secrets_to_process_env,
    )
    from agentic_platform.infrastructure.config import Settings

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("FIGMA_TOKEN", raising=False)
    settings = Settings(github_token="ghp_x", figma_token="figd_y")

    assert set(export_secrets_to_process_env(settings)) == {"GITHUB_TOKEN", "FIGMA_TOKEN"}
    assert os.environ["GITHUB_TOKEN"] == "ghp_x"
    assert os.environ["FIGMA_TOKEN"] == "figd_y"


def test_export_does_not_override_existing_env(monkeypatch) -> None:
    from agentic_platform.infrastructure.composition_root import (
        export_secrets_to_process_env,
    )
    from agentic_platform.infrastructure.config import Settings

    monkeypatch.setenv("GITHUB_TOKEN", "từ-shell")
    monkeypatch.delenv("FIGMA_TOKEN", raising=False)

    exported = export_secrets_to_process_env(Settings(github_token="từ-env-file"))
    assert "GITHUB_TOKEN" not in exported, "biến sẵn có trong shell phải thắng"
    assert os.environ["GITHUB_TOKEN"] == "từ-shell"


# ── Session policy: agent chạy được test, không chạm đường ghi ra ngoài ──


def test_session_policy_allows_verification_commands(tmp_path) -> None:
    from agentic_platform.infrastructure.session_policy import build_session_settings

    s = build_session_settings(tmp_path, None)
    allow = s["permissions"]["allow"]
    assert "Bash(pytest:*)" in allow
    assert "Bash(npm test:*)" in allow
    assert "Bash(git status:*)" in allow


def test_session_policy_denies_external_write(tmp_path) -> None:
    from agentic_platform.infrastructure.session_policy import build_session_settings

    deny = build_session_settings(tmp_path, None)["permissions"]["deny"]
    for forbidden in ("Bash(git commit:*)", "Bash(git push:*)", "Bash(rm -rf:*)"):
        assert forbidden in deny, f"{forbidden} phải bị chặn — commit/push chỉ qua approval"
    allow = build_session_settings(tmp_path, None)["permissions"]["allow"]
    assert not any("push" in a or "commit" in a for a in allow)


def test_session_policy_attaches_hook_when_script_exists(tmp_path) -> None:
    from agentic_platform.infrastructure.session_policy import build_session_settings

    hook = tmp_path / "pre_tool_guard.py"
    hook.write_text("# guard", encoding="utf-8")
    s = build_session_settings(tmp_path, hook)
    entry = s["hooks"]["PreToolUse"][0]
    assert entry["matcher"] == "Bash"
    assert str(hook) in entry["hooks"][0]["command"]


def test_session_policy_skips_hook_when_missing(tmp_path) -> None:
    from agentic_platform.infrastructure.session_policy import build_session_settings

    assert "hooks" not in build_session_settings(tmp_path, tmp_path / "khong-co.py")


def test_claude_args_carry_settings_file() -> None:
    args = build_claude_args("claude", _request(), "C:/data/settings.json")
    assert args[args.index("--settings") + 1] == "C:/data/settings.json"


# ── Chọn lệnh test theo repo đích ────────────────────────────────────


def test_test_command_prefers_human_override(tmp_path) -> None:
    from agentic_platform.adapters.outbound.tests_runner.subprocess_runner import (
        resolve_test_command,
    )

    argv = resolve_test_command(str(tmp_path), str(tmp_path), 'uv run pytest -q "tests/unit"')
    assert argv[:3] == ["uv", "run", "pytest"]


def test_test_command_uses_target_repo_venv(tmp_path) -> None:
    from agentic_platform.adapters.outbound.tests_runner.subprocess_runner import (
        resolve_test_command,
    )

    venv = tmp_path / ".venv" / "Scripts"
    venv.mkdir(parents=True)
    (venv / "python.exe").write_text("", encoding="utf-8")

    argv = resolve_test_command(str(tmp_path / "wt"), str(tmp_path))
    assert argv[0].endswith("python.exe")
    assert ".venv" in argv[0], "phải dùng venv của repo đích, không phải của control plane"
    assert argv[1:3] == ["-m", "pytest"]


def test_test_command_falls_back_to_npm_test(tmp_path) -> None:
    from agentic_platform.adapters.outbound.tests_runner.subprocess_runner import (
        resolve_test_command,
    )

    wt = tmp_path / "wt"
    wt.mkdir()
    (wt / "package.json").write_text('{"scripts": {"test": "vitest run"}}', encoding="utf-8")

    assert resolve_test_command(str(wt), str(tmp_path)) == ["npm", "test"]


def test_test_command_defaults_to_current_python(tmp_path) -> None:
    import sys

    from agentic_platform.adapters.outbound.tests_runner.subprocess_runner import (
        resolve_test_command,
    )

    argv = resolve_test_command(str(tmp_path), str(tmp_path))
    assert argv[0] == sys.executable


# ── Lỗi hạ tầng ở exit 1 (fixture hỏng) vs test đỏ thật ──────────────


def test_pytest_outcome_reads_summary_line() -> None:
    from agentic_platform.adapters.outbound.tests_runner.subprocess_runner import (
        parse_pytest_outcome,
    )

    out = "ERROR tests/a.py\nERROR tests/b.py\n2 failed, 5 passed, 3 errors in 1.23s"
    assert parse_pytest_outcome(out) == {"passed": 5, "failed": 2, "errors": 3}


def test_fixture_errors_only_are_environment_failure() -> None:
    """Đúng ca sales_dw: collection xong, fixture chết vì thiếu DB → exit 1."""
    from agentic_platform.adapters.outbound.tests_runner.subprocess_runner import (
        is_environment_failure,
    )

    out = "ERROR apps/chat/tests/integration/test_crm_bridge_rls.py\n41 errors in 12.05s"
    assert is_environment_failure(1, out) is True


def test_real_test_failures_are_not_environment_failure() -> None:
    from agentic_platform.adapters.outbound.tests_runner.subprocess_runner import (
        is_environment_failure,
    )

    assert is_environment_failure(1, "3 failed, 10 passed in 2.0s") is False
    # có test chạy được lẫn lỗi setup ⇒ vẫn để agent sửa
    assert is_environment_failure(1, "1 failed, 4 passed, 2 errors in 2.0s") is False


def test_collection_error_still_environment_failure() -> None:
    from agentic_platform.adapters.outbound.tests_runner.subprocess_runner import (
        is_environment_failure,
    )

    assert is_environment_failure(2, "!!! Interrupted: 165 errors during collection !!!") is True


def test_test_env_file_is_loaded_not_copied(tmp_path) -> None:
    """Credentials nạp vào env của tiến trình test, KHÔNG chép vào worktree."""
    from agentic_platform.adapters.outbound.tests_runner.subprocess_runner import (
        load_test_env,
    )

    env = tmp_path / "target.env"
    env.write_text(
        'DW_DATABASE_URL=postgres://x\n# comment\nDW_TEST_DB_HOST="localhost"\n', encoding="utf-8"
    )

    loaded = load_test_env(str(env))
    assert loaded["DW_DATABASE_URL"] == "postgres://x"
    assert loaded["DW_TEST_DB_HOST"] == "localhost"
    assert load_test_env("") == {}
    assert load_test_env(str(tmp_path / "khong-co.env")) == {}
