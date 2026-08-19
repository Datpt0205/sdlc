from __future__ import annotations

from agentic_platform.application.spec.parser import parse_spec

SPEC = """# Feature: Health endpoint

## Goal
Liveness check.

## Acceptance Criteria
- AC-01: GET /health returns 200.
- **AC-02**: body equals {"status": "ok"}.
* AC-03 - automated test exists.

## Design
Figma: https://figma.com/design/abc123
"""


def test_parses_title_and_acceptance() -> None:
    doc = parse_spec(SPEC)
    assert doc.title == "Feature: Health endpoint"
    refs = [ac.ref for ac in doc.acceptance]
    assert refs == ["AC-01", "AC-02", "AC-03"]
    assert doc.acceptance[0].text.startswith("GET /health")
    assert doc.is_implementation_ready


def test_detects_figma_url() -> None:
    doc = parse_spec(SPEC)
    assert doc.figma_urls == ("https://figma.com/design/abc123",)


def test_spec_without_acceptance_is_not_ready() -> None:
    doc = parse_spec("# Something\n\nNo criteria here.")
    assert not doc.is_implementation_ready
    assert doc.missing_inputs() == ["acceptance_criteria"]
