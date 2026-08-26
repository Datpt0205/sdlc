"use client";

// Execution metrics (PLAN.md §40 Phase 6). Mọi con số lấy từ endpoint
// /metrics — backend tính từ run_events, UI không tự suy diễn tiến độ.

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { RunMetrics } from "@/lib/types";

export function fmtDuration(seconds: number | null): string {
  if (seconds == null) return "—";
  const s = Math.max(0, Math.round(seconds));
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${String(s % 60).padStart(2, "0")}s`;
  return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
}

export function fmtTokens(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}

export function fmtCost(usd: number): string {
  return usd > 0 ? `$${usd.toFixed(4)}` : "—";
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="metric">
      <div className="n">{value}</div>
      <div className="l">{label}</div>
    </div>
  );
}

export function metricTiles(m: RunMetrics): { label: string; value: string }[] {
  return [
    { label: "Thời lượng", value: fmtDuration(m.duration_seconds) },
    { label: "Task chính", value: String(m.main_agent_tasks) },
    { label: "Subagent", value: String(m.subagent_runs) },
    { label: "Session", value: String(m.coding_sessions) },
    { label: "Turns", value: String(m.coding_turns) },
    { label: "Tool calls", value: String(m.tool_calls) },
    { label: "MCP calls", value: String(m.mcp_calls) },
    { label: "File đổi", value: String(m.files_changed) },
    { label: "Tests", value: `${m.tests_passed}/${m.tests_run}` },
    { label: "Repair", value: String(m.repair_loops) },
    {
      label: "Acceptance",
      value: `${m.acceptance_covered}/${m.acceptance_total}`,
    },
    { label: "Events", value: String(m.events_total) },
    { label: "Token vào", value: fmtTokens(m.input_tokens) },
    { label: "Token ra", value: fmtTokens(m.output_tokens) },
    {
      label: "Token cache",
      value: fmtTokens(m.cache_read_tokens + m.cache_creation_tokens),
    },
    { label: "Chi phí", value: fmtCost(m.cost_usd) },
  ];
}

export function MetricsPanel({ runId }: { runId: string }) {
  const { data, error } = useQuery({
    queryKey: ["metrics", runId],
    queryFn: () => api.getMetrics(runId),
    refetchInterval: 5000,
  });

  return (
    <div className="card">
      <div className="section-head">
        <h3 style={{ margin: 0 }}>Metrics</h3>
        <span className="muted" title="Token và chi phí do Claude Code CLI báo về trong event result; platform chỉ cộng lại, không ước lượng.">
          số do CLI báo
        </span>
      </div>
      {error && <p className="muted">Không lấy được metrics.</p>}
      {!data && !error && <p className="muted">Đang tính…</p>}
      {data && (
        <div className="metrics">
          {metricTiles(data).map((t) => (
            <Metric key={t.label} label={t.label} value={t.value} />
          ))}
        </div>
      )}
    </div>
  );
}
