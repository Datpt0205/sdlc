"""Unit tests — DeepAgentsOrchestratorAdapter (P8), không gọi LLM thật."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentic_platform.adapters.outbound.orchestrator.deep_agents_adapter import (
    DeepAgentsOrchestratorAdapter,
    PlanItemModel,
    PlanModel,
    _ensure_coverage,
    _make_repo_tools,
)
from agentic_platform.adapters.outbound.orchestrator.simple_planner import (
    SimplePlannerOrchestrator,
)
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.execution.values import RepositoryLocation, SpecReference
from agentic_platform.domain.planning.plan import ExecutionPlan, PlanItem
from agentic_platform.infrastructure.composition_root import Container
from agentic_platform.infrastructure.config import Settings

SPEC = """# Feature
## Acceptance Criteria
- AC-01: a
- AC-02: b
"""


def make_run(repo: str = "C:/repo") -> ExecutionRun:
    return ExecutionRun(
        id="r1",
        repository=RepositoryLocation(repo, "main"),
        spec=SpecReference("s", "a", "h"),
    )


# ── _ensure_coverage ─────────────────────────────────────────────────


def test_ensure_coverage_appends_task_for_missing_acs() -> None:
    plan = ExecutionPlan(
        run_id="r1",
        items=[PlanItem(id="T-01", title="x", acceptance_refs=("AC-01",))],
    )
    fixed = _ensure_coverage(plan, ["AC-01", "AC-02"])
    assert len(fixed.items) == 2
    assert fixed.items[-1].acceptance_refs == ("AC-02",)


def test_ensure_coverage_noop_when_complete() -> None:
    plan = ExecutionPlan(
        run_id="r1",
        items=[PlanItem(id="T-01", title="x", acceptance_refs=("AC-01", "AC-02"))],
    )
    assert len(_ensure_coverage(plan, ["AC-01", "AC-02"]).items) == 1


# ── repo tools sandbox ───────────────────────────────────────────────


def test_repo_tools_are_read_only_and_sandboxed(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def health():\n    return 'ok'\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    list_files, read_file, search = _make_repo_tools(str(tmp_path))

    assert "app.py" in list_files()
    assert "health" in read_file("app.py")
    assert "app.py:1" in search(r"def health")
    with pytest.raises(ValueError):
        read_file("../outside.txt")


# ── fallback behaviour ───────────────────────────────────────────────


async def test_build_plan_falls_back_to_simple_planner_on_agent_error(
    monkeypatch, tmp_path: Path
) -> None:
    adapter = DeepAgentsOrchestratorAdapter(model="openai:gpt-4.1")

    async def boom(run, prompt, response_format):
        raise RuntimeError("no api key / network down")

    monkeypatch.setattr(adapter, "_run_agent", boom)
    plan = await adapter.build_plan(make_run(str(tmp_path)), SPEC)
    refs = {r for it in plan.items for r in it.acceptance_refs}
    assert {"AC-01", "AC-02"} <= refs, "fallback plan vẫn phải cover mọi AC"


async def test_build_plan_uses_structured_response(monkeypatch, tmp_path: Path) -> None:
    adapter = DeepAgentsOrchestratorAdapter(model="openai:gpt-4.1")
    structured = PlanModel(
        items=[PlanItemModel(id="T-01", title="impl AC-01", acceptance_refs=["AC-01"])]
    )

    async def fake(run, prompt, response_format):
        return "", structured

    monkeypatch.setattr(adapter, "_run_agent", fake)
    plan = await adapter.build_plan(make_run(str(tmp_path)), SPEC)
    # AC-02 bị model bỏ sót → _ensure_coverage thêm task
    assert plan.items[0].title == "impl AC-01"
    assert any("AC-02" in it.acceptance_refs for it in plan.items)


async def test_gather_context_falls_back(monkeypatch, tmp_path: Path) -> None:
    adapter = DeepAgentsOrchestratorAdapter(model="openai:gpt-4.1")

    async def boom(run, prompt, response_format):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(adapter, "_run_agent", boom)
    result = await adapter.gather_context(make_run(str(tmp_path)), SPEC)
    assert result.startswith("# Codebase map")


# ── composition root selection ───────────────────────────────────────


def _settings(tmp_path: Path, **kwargs) -> Settings:
    # _env_file=None: test không được ăn theo apps/api/.env của developer
    return Settings(
        _env_file=None,
        data_dir=str(tmp_path / "data"),
        worktree_dir=str(tmp_path / "wt"),
        **kwargs,
    )


def _isolate_env(monkeypatch) -> None:
    for var in ("ORCHESTRATOR", "ORCHESTRATOR_MODEL", "OPENAI_API_KEY", "OPENAI_BASE_URL"):
        monkeypatch.delenv(var, raising=False)


def test_container_defaults_to_simple_planner(tmp_path: Path, monkeypatch) -> None:
    _isolate_env(monkeypatch)
    container = Container(_settings(tmp_path))
    assert isinstance(container.orchestrator, SimplePlannerOrchestrator)


def test_container_falls_back_without_api_key(tmp_path: Path, monkeypatch) -> None:
    _isolate_env(monkeypatch)
    container = Container(_settings(tmp_path, orchestrator="deep_agents"))
    assert isinstance(container.orchestrator, SimplePlannerOrchestrator)


def test_container_builds_deep_agents_with_key(tmp_path: Path, monkeypatch) -> None:
    _isolate_env(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    container = Container(_settings(tmp_path, orchestrator="deep_agents"))
    assert isinstance(container.orchestrator, DeepAgentsOrchestratorAdapter)
