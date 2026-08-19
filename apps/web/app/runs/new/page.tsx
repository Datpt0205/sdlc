"use client";

// Screen 2 — New Run (PLAN.md §17.2). Spec là source of truth; không có nút
// "Generate Spec" (ADR-006/011).

import { useMutation } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";

export default function NewRunPage() {
  const router = useRouter();
  const [repo, setRepo] = useState("");
  const [branch, setBranch] = useState("main");
  const [spec, setSpec] = useState("");
  const [title, setTitle] = useState("");
  const [figma, setFigma] = useState("");
  const [github, setGithub] = useState("");
  const [worktree, setWorktree] = useState(true);
  const [approval, setApproval] = useState(true);
  const [runTests, setRunTests] = useState(true);
  const [repairLoops, setRepairLoops] = useState(2);

  const create = useMutation({
    mutationFn: api.createRun,
    onSuccess: (run) => router.push(`/runs/${run.id}`),
  });

  return (
    <div style={{ maxWidth: 860 }}>
      <h1>New Run</h1>
      <p className="muted">
        Đầu vào là <b>approved spec</b> (Markdown, có AC-xx). Hệ thống không tự
        tạo spec — thiếu acceptance criteria thì run sẽ BLOCKED chờ bổ sung.
      </p>
      <form
        className="card"
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate({
            repository_path: repo,
            base_branch: branch,
            spec_path: spec,
            run_title: title || null,
            figma_url: figma || null,
            github_context_url: github || null,
            create_isolated_worktree: worktree,
            require_commit_approval: approval,
            run_tests: runTests,
            execution_budget: { max_repair_loops: repairLoops },
          });
        }}
      >
        <label>
          Repository path
          <input
            value={repo}
            onChange={(e) => setRepo(e.target.value)}
            placeholder="C:\Users\...\.local-data\demo-repo"
            required
          />
        </label>
        <div className="form-grid">
          <label>
            Base branch
            <input
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
              required
            />
          </label>
          <label>
            Run title <span className="opt">(ghi chú, không thay spec)</span>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Implement feature X"
            />
          </label>
        </div>
        <label>
          Approved spec path
          <input
            value={spec}
            onChange={(e) => setSpec(e.target.value)}
            placeholder="C:\Users\...\fixtures\specs\add-health-endpoint.md"
            required
          />
        </label>
        <div className="form-grid">
          <label>
            Figma URL <span className="opt">(optional)</span>
            <input
              value={figma}
              onChange={(e) => setFigma(e.target.value)}
              placeholder="https://figma.com/design/..."
            />
          </label>
          <label>
            GitHub Issue/PR URL <span className="opt">(optional)</span>
            <input
              value={github}
              onChange={(e) => setGithub(e.target.value)}
              placeholder="https://github.com/org/repo/issues/123"
            />
          </label>
        </div>
        <div className="form-grid">
          <label>
            Auto-fix retries (max repair loops)
            <input
              type="number"
              min={0}
              max={5}
              value={repairLoops}
              onChange={(e) => setRepairLoops(Number(e.target.value))}
            />
          </label>
        </div>
        <div style={{ marginTop: 12 }}>
          <div className="checkrow">
            <input
              id="wt"
              type="checkbox"
              checked={worktree}
              onChange={(e) => setWorktree(e.target.checked)}
            />
            <label htmlFor="wt" style={{ margin: 0 }}>
              Tạo isolated worktree (khuyến nghị — không đụng main tree)
            </label>
          </div>
          <div className="checkrow">
            <input
              id="ap"
              type="checkbox"
              checked={approval}
              onChange={(e) => setApproval(e.target.checked)}
            />
            <label htmlFor="ap" style={{ margin: 0 }}>
              Yêu cầu human approval trước commit
            </label>
          </div>
          <div className="checkrow">
            <input
              id="tt"
              type="checkbox"
              checked={runTests}
              onChange={(e) => setRunTests(e.target.checked)}
            />
            <label htmlFor="tt" style={{ margin: 0 }}>
              Chạy tests (verification gate)
            </label>
          </div>
        </div>
        {create.error && (
          <div className="failed-box" style={{ marginTop: 12 }}>
            {(create.error as Error).message}
          </div>
        )}
        <div style={{ marginTop: 16, display: "flex", gap: 10 }}>
          <button type="submit" className="primary" disabled={create.isPending}>
            {create.isPending ? "Đang tạo…" : "Start Run"}
          </button>
          <button type="button" onClick={() => router.push("/")}>
            Huỷ
          </button>
        </div>
      </form>
    </div>
  );
}
