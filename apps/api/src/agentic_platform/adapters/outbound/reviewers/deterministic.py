"""Deterministic reviewers — Phase 3 (P10).

Read-only với source (ADR-012), trả structured finding contract. LLM reviewer
subagents (Phase sau) implement cùng ReviewerPort, pipeline không đổi.
"""

from __future__ import annotations

import re

from agentic_platform.application.dto import ReviewFinding, ReviewRequest, ReviewResult

_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "Hardcoded credential",
        re.compile(r"(?i)\b(api[_-]?key|secret|token|password)\b\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
    ),
]

_DEBUG_RULES: list[tuple[str, re.Pattern[str], tuple[str, ...]]] = [
    ("print() còn sót", re.compile(r"^\s*print\("), (".py",)),
    ("console.log còn sót", re.compile(r"console\.log\("), (".ts", ".tsx", ".js", ".jsx")),
    ("TODO/FIXME mới", re.compile(r"\b(TODO|FIXME)\b"), ()),
]

_TEST_PATH_RE = re.compile(r"(^|[/\\])(tests?[/\\]|test_[^/\\]*$|[^/\\]*[._]test\.[a-z]+$)")
_DOC_EXTENSIONS = (".md", ".txt", ".rst")


def _added_lines_by_file(diff_text: str) -> list[tuple[str, str]]:
    """Parse unified diff → [(file_path, added_line)]."""
    result: list[tuple[str, str]] = []
    current = ""
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            current = line[4:].strip()
            current = current[2:] if current.startswith("b/") else current
        elif line.startswith("+") and not line.startswith("+++"):
            result.append((current, line[1:]))
    return result


class ChangesPresentReviewer:
    """Block nếu coding session không tạo ra thay đổi nào."""

    name = "change-reviewer"

    async def review(self, request: ReviewRequest) -> ReviewResult:
        if not request.changed_paths:
            return ReviewResult(
                reviewer=self.name,
                status="block",
                summary="Không có thay đổi nào được tạo ra",
                findings=(
                    ReviewFinding(
                        severity="critical",
                        title="Diff trống sau coding session",
                        evidence=("git status --porcelain: empty",),
                        recommended_action=(
                            "Xem coding session logs; spec có thể ngoài khả năng executor"
                        ),
                    ),
                ),
            )
        return ReviewResult(
            reviewer=self.name,
            status="pass",
            summary=f"{len(request.changed_paths)} files thay đổi",
        )


class HygieneReviewer:
    """Code hygiene cơ bản trên các dòng ADDED: secret, debug code, TODO mới."""

    name = "code-reviewer"

    async def review(self, request: ReviewRequest) -> ReviewResult:
        findings: list[ReviewFinding] = []
        for path, line in _added_lines_by_file(request.diff_text):
            for label, pattern in _SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append(
                        ReviewFinding(
                            severity="critical",
                            title=f"Nghi lộ secret: {label}",
                            evidence=(f"{path}: {line.strip()[:80]}",),
                            recommended_action="Xoá secret khỏi diff, dùng env var",
                        )
                    )
            if _TEST_PATH_RE.search(path):
                continue  # debug/TODO trong test không đáng chặn
            for label, pattern, exts in _DEBUG_RULES:
                if exts and not path.endswith(exts):
                    continue
                if pattern.search(line):
                    findings.append(
                        ReviewFinding(
                            severity="low",
                            title=label,
                            evidence=(f"{path}: {line.strip()[:80]}",),
                            recommended_action="Dọn trước khi commit",
                        )
                    )
        has_critical = any(f.severity == "critical" for f in findings)
        status = "block" if has_critical else ("warning" if findings else "pass")
        return ReviewResult(
            reviewer=self.name,
            status=status,
            summary=(
                "sạch"
                if not findings
                else f"{len(findings)} finding ({'có secret' if has_critical else 'hygiene'})"
            ),
            findings=tuple(findings),
        )


class TestEvidenceReviewer:
    """Source đổi mà không có test nào đổi → warning; tests đỏ → block."""

    name = "test-reviewer"

    async def review(self, request: ReviewRequest) -> ReviewResult:
        if not request.tests_passed:
            return ReviewResult(
                reviewer=self.name,
                status="block",
                summary="Verification chưa pass",
                findings=(
                    ReviewFinding(
                        severity="high",
                        title="Tests chưa xanh khi vào review",
                        recommended_action="Không được review khi VERIFYING chưa pass",
                    ),
                ),
            )
        source_changed = [
            p
            for p in request.changed_paths
            if not p.endswith(_DOC_EXTENSIONS) and not _TEST_PATH_RE.search(p)
        ]
        test_changed = [p for p in request.changed_paths if _TEST_PATH_RE.search(p)]
        if source_changed and not test_changed:
            return ReviewResult(
                reviewer=self.name,
                status="warning",
                summary="Source đổi nhưng không có test mới/cập nhật",
                findings=(
                    ReviewFinding(
                        severity="medium",
                        title="Thiếu test evidence cho thay đổi",
                        evidence=tuple(source_changed[:10]),
                        recommended_action="Thêm test cho acceptance criteria bị ảnh hưởng",
                    ),
                ),
            )
        return ReviewResult(
            reviewer=self.name,
            status="pass",
            summary=f"{len(test_changed)} test files touched, tests xanh",
        )


class AcceptanceCoverageReviewer:
    """Acceptance traceability gate (PLAN.md §25): mọi AC phải được plan cover."""

    name = "acceptance-gate"

    async def review(self, request: ReviewRequest) -> ReviewResult:
        covered: set[str] = set()
        for item in request.plan_items:
            covered.update(item.get("acceptance_refs", []))
        uncovered = [ref for ref in request.acceptance_refs if ref not in covered]
        if uncovered:
            return ReviewResult(
                reviewer=self.name,
                status="block",
                summary=f"{len(uncovered)} AC không được plan cover",
                findings=(
                    ReviewFinding(
                        severity="critical",
                        title="Acceptance criteria ngoài plan",
                        evidence=tuple(uncovered),
                        recommended_action="Bổ sung plan item trace về các AC này",
                    ),
                ),
            )
        return ReviewResult(
            reviewer=self.name,
            status="pass",
            summary=f"{len(request.acceptance_refs)}/{len(request.acceptance_refs)} AC covered",
        )


def default_reviewers() -> list:
    return [
        ChangesPresentReviewer(),
        AcceptanceCoverageReviewer(),
        TestEvidenceReviewer(),
        HygieneReviewer(),
    ]
