"use client";

// Screen 1 — Dashboard (PLAN.md §17.1): tạo run ngay tại đây, trạng thái tổng,
// danh sách run (lọc được theo trạng thái) và trace xuyên run.
// Mọi con số derive từ dữ liệu thật; không có progress giả.

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { phaseLabel, statusLabel } from "@/lib/labels";
import { RunForm } from "@/components/RunForm";
import { TraceFeed } from "@/components/TraceFeed";
import type { RunStatus } from "@/lib/types";

function fmtTime(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
  });
}

function fmtTokens(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
}

// Ô số liệu nào lọc được bảng thì khai báo statuses; ô thuần thông tin thì không.
const STAT_FILTERS: { label: string; statuses: RunStatus[] | null; accent?: boolean }[] = [
  { label: "Tất cả", statuses: null },
  { label: "Đang chạy", statuses: ["RUNNING", "PENDING"] },
  { label: "Chờ duyệt", statuses: ["AWAITING_APPROVAL"], accent: true },
  { label: "Hoàn tất", statuses: ["COMPLETED"] },
  { label: "Bị chặn", statuses: ["BLOCKED"] },
  { label: "Thất bại", statuses: ["FAILED", "CANCELLED"] },
];

export default function DashboardPage() {
  const router = useRouter();
  const [filter, setFilter] = useState<string>("Tất cả");

  const { data: runs, error } = useQuery({
    queryKey: ["runs"],
    queryFn: api.listRuns,
    refetchInterval: 4000,
  });
  const { data: overview } = useQuery({
    queryKey: ["overview"],
    queryFn: () => api.getOverview(25),
    refetchInterval: 4000,
  });

  const counts: Record<string, number> = {
    "Tất cả": overview?.total ?? 0,
    "Đang chạy": overview?.running ?? 0,
    "Chờ duyệt": overview?.awaiting_approval ?? 0,
    "Hoàn tất": overview?.completed ?? 0,
    "Bị chặn": overview?.blocked ?? 0,
    "Thất bại": overview?.failed ?? 0,
  };

  const active = STAT_FILTERS.find((s) => s.label === filter) ?? STAT_FILTERS[0];
  const visible = (runs ?? []).filter(
    (r) => active.statuses === null || active.statuses.includes(r.status),
  );

  return (
    <div>
      <RunForm />

      {error && (
        <div className="failed-box">
          Không gọi được API tại <code>{api.base}</code> — backend đã chạy chưa?
        </div>
      )}

      <div className="stat-row">
        {STAT_FILTERS.map((s) => (
          <button
            key={s.label}
            type="button"
            className={`stat${filter === s.label ? " on" : ""}${
              s.accent && counts[s.label] ? " accent" : ""
            }`}
            onClick={() => setFilter(s.label)}
          >
            <span className="n">{counts[s.label]}</span>
            <span className="l">{s.label}</span>
          </button>
        ))}
        <div className="stat static">
          <span className="n">{overview?.usage.coding_sessions ?? 0}</span>
          <span className="l">Coding session</span>
        </div>
        <div className="stat static">
          <span className="n">
            {fmtTokens(
              (overview?.usage.input_tokens ?? 0) + (overview?.usage.output_tokens ?? 0),
            )}
          </span>
          <span className="l">Token</span>
        </div>
        <div className="stat static">
          <span className="n">
            {overview?.usage.cost_usd ? `$${overview.usage.cost_usd.toFixed(2)}` : "—"}
          </span>
          <span className="l">Chi phí</span>
        </div>
      </div>

      <div className="dash">
        <div className="card" style={{ padding: 0, overflow: "hidden" }}>
          <div className="card-head">
            <h2>Runs</h2>
            <span className="muted">
              {filter === "Tất cả"
                ? "bấm một dòng để mở cockpit"
                : `đang lọc: ${filter} · bấm "Tất cả" để bỏ lọc`}
            </span>
          </div>
          {visible.length === 0 && (
            <div className="empty">
              <p>
                {runs && runs.length > 0
                  ? `Không có run nào ở trạng thái "${filter}".`
                  : "Chưa có run nào. Chọn spec ở trên rồi bấm Chạy."}
              </p>
              {(!runs || runs.length === 0) && (
                <p className="muted">
                  Chưa có repo thử? Chạy{" "}
                  <code>python scripts/setup_fixture_repo.py</code>
                </p>
              )}
            </div>
          )}
          {visible.length > 0 && (
            <table className="list">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Repo</th>
                  <th>Branch</th>
                  <th>Trạng thái</th>
                  <th>Bắt đầu</th>
                  <th>Commit</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((run) => (
                  <tr key={run.id} onClick={() => router.push(`/runs/${run.id}`)}>
                    <td>
                      <b>{run.run_title ?? run.id.slice(0, 8)}</b>
                      <div className="muted">{run.id.slice(0, 8)}</div>
                    </td>
                    <td className="muted">{run.repository_path.split(/[\\/]/).pop()}</td>
                    <td>
                      <code>{run.branch_name ?? "—"}</code>
                    </td>
                    <td>
                      <span className={`pill ${run.status}`}>
                        {statusLabel(run.status)}
                      </span>
                      {run.status === "RUNNING" && (
                        <div className="muted" style={{ marginTop: 3 }}>
                          {phaseLabel(run.phase)}
                        </div>
                      )}
                    </td>
                    <td className="muted">{fmtTime(run.started_at)}</td>
                    <td>
                      {run.commit_sha ? (
                        <code>{run.commit_sha.slice(0, 7)}</code>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="card">
          <div className="section-head">
            <h2>Trace gần nhất</h2>
            <span className="muted">mọi run</span>
          </div>
          <TraceFeed events={overview?.recent_events ?? []} />
        </div>
      </div>
    </div>
  );
}
