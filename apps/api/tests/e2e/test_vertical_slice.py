"""Golden vertical slice (Scenario A) — end-to-end qua HTTP API với mock coding agent.

approved spec → create run → worktree → plan → coding → tests → review
→ approval → commit. Chạy thật trên temp git repo copy từ fixtures/demo-python-app.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from agentic_platform.infrastructure.config import Settings
from agentic_platform.main import create_app

ROOT = Path(__file__).resolve().parents[4]
FIXTURE_APP = ROOT / "fixtures" / "demo-python-app"
FIXTURE_SPEC = ROOT / "fixtures" / "specs" / "add-health-endpoint.md"


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


@pytest.fixture()
def demo_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "demo-repo"
    shutil.copytree(FIXTURE_APP, repo)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init")
    return repo


@pytest.fixture()
def app(tmp_path: Path):
    settings = Settings(
        coding_agent="mock",
        data_dir=str(tmp_path / "data"),
        worktree_dir=str(tmp_path / "worktrees"),
    )
    return create_app(settings)


async def test_scenario_a_spec_to_commit(app, demo_repo: Path) -> None:
    container = app.state.container
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. create run
        resp = await client.post(
            "/api/runs",
            json={
                "repository_path": str(demo_repo),
                "base_branch": "main",
                "spec_path": str(FIXTURE_SPEC),
                "run_title": "Add health endpoint",
            },
        )
        assert resp.status_code == 201, resp.text
        run_id = resp.json()["id"]

        # 2. chờ pipeline nền chạy đến approval gate
        await container.tasks.wait(run_id)
        resp = await client.get(f"/api/runs/{run_id}")
        detail = resp.json()
        assert detail["run"]["phase"] == "AWAITING_APPROVAL", detail
        assert detail["verification_passed"] is True
        assert [a["acceptance_ref"] for a in detail["acceptance"]] == [
            "AC-01",
            "AC-02",
            "AC-03",
        ]
        assert all(a["test_status"] == "tested" for a in detail["acceptance"])
        assert detail["plan_items"], "plan phải hiển thị được"
        approvals = detail["approvals"]
        assert len(approvals) == 1 and approvals[0]["status"] == "PENDING"

        # 3. diff phải có thay đổi thật
        diff = (await client.get(f"/api/runs/{run_id}/diff")).json()
        touched = {f["path"] for f in diff["files"]}
        assert "app.py" in touched
        assert any("test_health" in p for p in touched)

        # 4. events append-only có mặt các mốc chính
        types = [e.type for e in container.event_repo.list_events(run_id)]
        for expected in [
            "run.created",
            "run.started",
            "git.worktree_created",
            "plan.created",
            "coding.session_started",
            "test.completed",
            "review.completed",
            "approval.requested",
        ]:
            assert expected in types, f"thiếu event {expected}"
        seqs = [e.sequence for e in container.event_repo.list_events(run_id)]
        assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)

        # 5. approve → commit → COMPLETED
        resp = await client.post(
            f"/api/runs/{run_id}/approvals/{approvals[0]['id']}",
            json={"decision": "approve"},
        )
        assert resp.status_code == 200, resp.text
        detail = (await client.get(f"/api/runs/{run_id}")).json()
        assert detail["run"]["phase"] == "COMPLETED"
        commit_sha = detail["run"]["commit_sha"]
        assert commit_sha

        # 6. commit nằm trên branch agent/* trong worktree, repo gốc sạch
        worktree = detail["worktree_path"]
        log = subprocess.run(
            ["git", "-C", worktree, "log", "--oneline", "-1"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        assert "Add health endpoint" in log
        main_log = subprocess.run(
            ["git", "-C", str(demo_repo), "log", "--oneline"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        assert "Add health endpoint" not in main_log, "main branch không được đụng"


async def test_scenario_c_missing_acceptance_blocks(app, demo_repo: Path, tmp_path: Path) -> None:
    bad_spec = tmp_path / "bad-spec.md"
    bad_spec.write_text("# Feature\n\nKhông có acceptance criteria.", encoding="utf-8")
    container = app.state.container
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/runs",
            json={
                "repository_path": str(demo_repo),
                "base_branch": "main",
                "spec_path": str(bad_spec),
            },
        )
        run_id = resp.json()["id"]
        await container.tasks.wait(run_id)
        detail = (await client.get(f"/api/runs/{run_id}")).json()
        assert detail["run"]["status"] == "BLOCKED"
        assert detail["run"]["blocked_reason"] == "input_not_implementation_ready"

        # bổ sung spec đúng rồi resume (Scenario C resume từ safe state)
        resp = await client.post(
            f"/api/runs/{run_id}/inputs", json={"spec_path": str(FIXTURE_SPEC)}
        )
        assert resp.status_code == 200, resp.text
        await container.tasks.wait(run_id)
        detail = (await client.get(f"/api/runs/{run_id}")).json()
        assert detail["run"]["phase"] == "AWAITING_APPROVAL"
