"use client";

// Toàn bộ thao tác tạo run nằm ngay trang đầu: spec → ý định → kỹ năng →
// (tuỳ chọn) cấu hình nâng cao. Không phải chuyển trang.

import { useMutation, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { CapabilityPicker } from "@/components/CapabilityPicker";
import type { CapabilitySelection } from "@/lib/types";

export function RunForm() {
  const router = useRouter();
  const { data: defaults } = useQuery({
    queryKey: ["defaults"],
    queryFn: api.getDefaults,
  });

  const [specPath, setSpecPath] = useState("");
  const [intent, setIntent] = useState("");
  const [capabilities, setCapabilities] = useState<CapabilitySelection>({
    skills: [],
    agents: [],
    mcp_servers: [],
  });

  // Nâng cao — prefill từ defaults của server
  const [repo, setRepo] = useState("");
  const [branch, setBranch] = useState("main");
  const [worktree, setWorktree] = useState(true);
  const [approval, setApproval] = useState(true);
  const [runTests, setRunTests] = useState(true);
  const [createPr, setCreatePr] = useState(false);
  const [figma, setFigma] = useState("");
  const [github, setGithub] = useState("");
  const [repairLoops, setRepairLoops] = useState(2);
  const [runtimeMinutes, setRuntimeMinutes] = useState(30);
  const [maxSubagents, setMaxSubagents] = useState(10);
  const [costBudget, setCostBudget] = useState("");
  const [testCommand, setTestCommand] = useState("");

  useEffect(() => {
    if (!defaults) return;
    setRepo((c) => c || defaults.repository_path);
    setBranch((c) => c || defaults.base_branch);
    setSpecPath((c) => c || defaults.specs.find((s) => s.ready)?.path || "");
  }, [defaults]);

  const create = useMutation({
    mutationFn: () =>
      api.createRun({
        repository_path: repo,
        base_branch: branch,
        spec_path: specPath,
        run_title: intent || null,
        figma_url: figma || null,
        github_context_url: github || null,
        create_isolated_worktree: worktree,
        require_commit_approval: approval,
        allow_github_write: createPr,
        run_tests: runTests,
        test_command: testCommand,
        capabilities,
        execution_budget: {
          max_repair_loops: repairLoops,
          max_runtime_minutes: runtimeMinutes,
          max_subagents: maxSubagents,
          max_model_budget_usd: costBudget ? Number(costBudget) : null,
        },
      }),
    onSuccess: (run) => router.push(`/runs/${run.id}`),
  });

  const specs = defaults?.specs ?? [];
  const chosen = specs.find((s) => s.path === specPath);
  const ready = Boolean(repo && specPath) && !create.isPending;
  const gates = [
    worktree && "worktree cô lập",
    runTests && "chạy tests",
    approval && "dừng ở bước duyệt",
    createPr && "tạo pull request",
    testCommand && `test: ${testCommand}`,
  ].filter(Boolean) as string[];

  return (
    <div className="card composer">
      <div className="section-head">
        <h2>Chạy một run mới</h2>
        <span className="muted">
          {repo ? (
            <>
              repo <code>{repo.split(/[\\/]/).pop()}</code> · nhánh{" "}
              <code>{branch}</code>
            </>
          ) : (
            "chưa cấu hình repository — mở phần nâng cao"
          )}
        </span>
      </div>

      <div className="composer-row">
        <select value={specPath} onChange={(e) => setSpecPath(e.target.value)}>
          {specs.length === 0 && <option value="">— chưa có spec —</option>}
          {specs.map((s) => (
            <option key={s.path} value={s.path}>
              {s.title} {s.ready ? `(${s.acceptance_count} AC)` : "(thiếu AC)"}
            </option>
          ))}
        </select>
        <input
          value={intent}
          onChange={(e) => setIntent(e.target.value)}
          placeholder="Ý định của bạn — vd: thêm health endpoint để monitoring gọi được"
          onKeyDown={(e) => {
            if (e.key === "Enter" && ready) create.mutate();
          }}
        />
        <button
          type="button"
          className="primary"
          disabled={!ready}
          onClick={() => create.mutate()}
        >
          {create.isPending ? "Đang tạo…" : "Chạy"}
        </button>
      </div>
      {chosen && !chosen.ready && (
        <p className="hint" style={{ color: "var(--warn)" }}>
          Spec này chưa có acceptance criteria — run sẽ dừng ở trạng thái Bị chặn
          để bạn bổ sung.
        </p>
      )}

      <div className="composer-skills">
        <CapabilityPicker value={capabilities} onChange={setCapabilities} />
      </div>

      <details className="adv-inline">
        <summary>
          Cấu hình nâng cao
          <span className="muted" style={{ fontWeight: 400 }}>
            {" "}
            — đang dùng: {gates.join(" · ")}
            {repairLoops > 0 ? ` · tối đa ${repairLoops} lần tự sửa` : ""}
          </span>
        </summary>
        <div className="adv-body">
          <div className="form-grid">
            <label>
              Repository path
              <input
                value={repo}
                onChange={(e) => setRepo(e.target.value)}
                placeholder="C:\Users\...\repo"
              />
            </label>
            <label>
              Base branch
              <input value={branch} onChange={(e) => setBranch(e.target.value)} />
            </label>
          </div>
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
          <label>
            Lệnh chạy test{" "}
            <span className="opt">
              (trống = tự dò: venv của repo → npm test → python hiện tại)
            </span>
            <input
              value={testCommand}
              onChange={(e) => setTestCommand(e.target.value)}
              placeholder=".venv\Scripts\python.exe -m pytest apps/api/tests/unit -q"
            />
          </label>

          <div className="form-grid">
            <label>
              Số lần tự sửa tối đa
              <input
                type="number"
                min={0}
                max={5}
                value={repairLoops}
                onChange={(e) => setRepairLoops(Number(e.target.value))}
              />
            </label>
            <label>
              Trần thời gian chạy (phút)
              <input
                type="number"
                min={1}
                max={480}
                value={runtimeMinutes}
                onChange={(e) => setRuntimeMinutes(Number(e.target.value))}
              />
            </label>
          </div>
          <div className="form-grid">
            <label>
              Trần số subagent
              <input
                type="number"
                min={1}
                max={100}
                value={maxSubagents}
                onChange={(e) => setMaxSubagents(Number(e.target.value))}
              />
            </label>
            <label>
              Trần chi phí model (USD){" "}
              <span className="opt">(trống = không giới hạn)</span>
              <input
                type="number"
                min={0}
                step="0.01"
                value={costBudget}
                onChange={(e) => setCostBudget(e.target.value)}
                placeholder="vd: 2.00"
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
              <label htmlFor="wt">Tạo worktree cô lập — không đụng main tree</label>
            </div>
            <div className="checkrow">
              <input
                id="tt"
                type="checkbox"
                checked={runTests}
                onChange={(e) => setRunTests(e.target.checked)}
              />
              <label htmlFor="tt">Chạy tests (verification gate)</label>
            </div>
            <div className="checkrow">
              <input
                id="ap"
                type="checkbox"
                checked={approval}
                onChange={(e) => setApproval(e.target.checked)}
              />
              <label htmlFor="ap">Yêu cầu human approval trước commit</label>
            </div>
            <div className="checkrow">
              <input
                id="pr"
                type="checkbox"
                checked={createPr}
                onChange={(e) => setCreatePr(e.target.checked)}
              />
              <label htmlFor="pr">
                Push branch + tạo pull request sau khi duyệt{" "}
                <span className="opt">(cần remote origin; luôn phải duyệt trước)</span>
              </label>
            </div>
          </div>
        </div>
      </details>

      {create.error && (
        <div className="failed-box" style={{ marginTop: 12 }}>
          {(create.error as Error).message}
        </div>
      )}
    </div>
  );
}
