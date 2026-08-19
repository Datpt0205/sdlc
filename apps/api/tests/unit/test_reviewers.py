"""Unit tests — deterministic reviewers (Phase 3)."""

from __future__ import annotations

from agentic_platform.adapters.outbound.reviewers.deterministic import (
    AcceptanceCoverageReviewer,
    ChangesPresentReviewer,
    HygieneReviewer,
    TestEvidenceReviewer,
)
from agentic_platform.application.dto import ReviewRequest


def make_request(**kwargs) -> ReviewRequest:
    defaults: dict = dict(
        run_id="r1",
        worktree_path="/wt",
        spec_markdown="# spec",
        diff_text="",
        changed_paths=("app.py", "tests/test_app.py"),
        acceptance_refs=("AC-01",),
        plan_items=({"id": "T-01", "acceptance_refs": ["AC-01"]},),
        tests_passed=True,
    )
    defaults.update(kwargs)
    return ReviewRequest(**defaults)


# ── ChangesPresentReviewer ───────────────────────────────────────────


async def test_changes_present_blocks_on_empty_diff() -> None:
    result = await ChangesPresentReviewer().review(make_request(changed_paths=()))
    assert result.status == "block"
    assert result.findings[0].severity == "critical"


async def test_changes_present_passes_with_changes() -> None:
    result = await ChangesPresentReviewer().review(make_request())
    assert result.status == "pass"


# ── HygieneReviewer ──────────────────────────────────────────────────


async def test_hygiene_blocks_on_secret_in_added_lines() -> None:
    diff = '+++ b/config.py\n+API_KEY = "sk-live-abcdef1234567890"\n+AKIAIOSFODNN7EXAMPLE\n'
    result = await HygieneReviewer().review(make_request(diff_text=diff))
    assert result.status == "block"
    assert any("secret" in f.title.lower() or "key" in f.title.lower() for f in result.findings)


async def test_hygiene_warns_on_print_in_source_not_tests() -> None:
    diff = (
        "+++ b/app/service.py\n"
        '+    print("debug here")\n'
        "+++ b/tests/test_service.py\n"
        '+    print("in test - ok")\n'
    )
    result = await HygieneReviewer().review(make_request(diff_text=diff))
    assert result.status == "warning"
    assert len(result.findings) == 1
    assert "service.py" in result.findings[0].evidence[0]


async def test_hygiene_passes_clean_diff() -> None:
    diff = "+++ b/app.py\n+def health():\n+    return {'status': 'ok'}\n"
    result = await HygieneReviewer().review(make_request(diff_text=diff))
    assert result.status == "pass"


# ── TestEvidenceReviewer ─────────────────────────────────────────────


async def test_test_evidence_warns_when_source_changed_without_tests() -> None:
    result = await TestEvidenceReviewer().review(
        make_request(changed_paths=("app.py", "service.py"))
    )
    assert result.status == "warning"


async def test_test_evidence_passes_when_tests_touched() -> None:
    result = await TestEvidenceReviewer().review(
        make_request(changed_paths=("app.py", "tests/test_health.py"))
    )
    assert result.status == "pass"


async def test_test_evidence_blocks_when_tests_not_passed() -> None:
    result = await TestEvidenceReviewer().review(make_request(tests_passed=False))
    assert result.status == "block"


async def test_docs_only_change_needs_no_tests() -> None:
    result = await TestEvidenceReviewer().review(make_request(changed_paths=("README.md",)))
    assert result.status == "pass"


# ── AcceptanceCoverageReviewer ───────────────────────────────────────


async def test_acceptance_gate_blocks_uncovered_ac() -> None:
    result = await AcceptanceCoverageReviewer().review(
        make_request(
            acceptance_refs=("AC-01", "AC-02"),
            plan_items=({"id": "T-01", "acceptance_refs": ["AC-01"]},),
        )
    )
    assert result.status == "block"
    assert "AC-02" in result.findings[0].evidence


async def test_acceptance_gate_passes_full_coverage() -> None:
    result = await AcceptanceCoverageReviewer().review(make_request())
    assert result.status == "pass"
