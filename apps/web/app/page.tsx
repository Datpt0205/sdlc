"use client";

// Screen 1 — Agentic Coding Runs (PLAN.md §17.1)

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";

function fmtTime(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
  });
}

export default function RunsPage() {
  const router = useRouter();
  const { data, isLoading, error } = useQuery({
    queryKey: ["runs"],
    queryFn: api.listRuns,
    refetchInterval: 4000,
  });

  return (
    <div>
      <h1>Agentic Coding Runs</h1>
      {isLoading && <p className="muted">Đang tải…</p>}
      {error && (
        <div className="failed-box">
          Không gọi được API — backend đã chạy chưa? (
          <code>uv run uvicorn agentic_platform.main:app --port 8000</code>)
        </div>
      )}
      {data && data.length === 0 && (
        <div className="card">
          <p>
            Chưa có run nào. Bấm <b>+ New Run</b> để đưa vào một approved spec +
            repository — hệ thống sẽ tự phân tích, lập plan, code trong worktree
            cô lập và dừng ở bước duyệt.
          </p>
          <p className="muted">
            Chưa có repo thử? Chạy <code>python scripts/setup_fixture_repo.py</code>{" "}
            để tạo fixture repo + spec mẫu.
          </p>
        </div>
      )}
      {data && data.length > 0 && (
        <div className="card" style={{ padding: 0, overflow: "hidden" }}>
          <table className="list">
            <thead>
              <tr>
                <th>Run</th>
                <th>Repo</th>
                <th>Branch</th>
                <th>Trạng thái</th>
                <th>Phase</th>
                <th>Bắt đầu</th>
                <th>Commit</th>
              </tr>
            </thead>
            <tbody>
              {data.map((run) => (
                <tr key={run.id} onClick={() => router.push(`/runs/${run.id}`)}>
                  <td>
                    <b>{run.run_title ?? run.id.slice(0, 8)}</b>
                    <div className="muted">{run.id.slice(0, 8)}</div>
                  </td>
                  <td className="muted">
                    {run.repository_path.split(/[\\/]/).pop()}
                  </td>
                  <td>
                    <code>{run.branch_name ?? "—"}</code>
                  </td>
                  <td>
                    <span className={`pill ${run.status}`}>{run.status}</span>
                  </td>
                  <td className="muted">{run.phase}</td>
                  <td className="muted">{fmtTime(run.started_at)}</td>
                  <td>
                    <code>{run.commit_sha?.slice(0, 7) ?? "—"}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
