"use client";

// Run comparison (PLAN.md §40 Phase 6) — hai run, cùng một định nghĩa metric
// do backend tính từ event log.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";
import { metricTiles } from "@/components/MetricsPanel";
import { statusLabel } from "@/lib/labels";

export default function ComparePage() {
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [submitted, setSubmitted] = useState<[string, string] | null>(null);

  const { data: runs } = useQuery({ queryKey: ["runs"], queryFn: api.listRuns });
  const { data, error, isFetching } = useQuery({
    queryKey: ["compare", submitted],
    queryFn: () => api.compareRuns(submitted![0], submitted![1]),
    enabled: submitted !== null,
  });

  const options = runs ?? [];
  const rows =
    data != null
      ? metricTiles(data.a).map((tile, i) => ({
          label: tile.label,
          a: tile.value,
          b: metricTiles(data.b)[i].value,
        }))
      : [];

  return (
    <div className="shell-narrow" style={{ margin: "0 auto" }}>
      <h1>So sánh run</h1>
      <p className="lead">
        Chọn hai run đã chạy để đối chiếu duration, turns, tool calls, tests,
        repair loops và chi phí.
      </p>
      <form
        className="card"
        onSubmit={(e) => {
          e.preventDefault();
          if (a && b) setSubmitted([a, b]);
        }}
      >
        <div className="form-grid">
          <label>
            Run A
            <select value={a} onChange={(e) => setA(e.target.value)} required>
              <option value="">— chọn run —</option>
              {options.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.run_title ?? r.id.slice(0, 8)} · {statusLabel(r.status)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Run B
            <select value={b} onChange={(e) => setB(e.target.value)} required>
              <option value="">— chọn run —</option>
              {options.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.run_title ?? r.id.slice(0, 8)} · {statusLabel(r.status)}
                </option>
              ))}
            </select>
          </label>
        </div>
        <button type="submit" className="primary" style={{ marginTop: 12 }}>
          {isFetching ? "Đang so sánh…" : "So sánh"}
        </button>
      </form>

      {error && (
        <div className="failed-box">{(error as Error).message}</div>
      )}

      {data && (
        <div className="card">
          <div className="compare-grid">
            <div className="lbl">
              <b>{data.a.run_title ?? data.a.run_id.slice(0, 8)}</b>
              <div>{data.a.status}</div>
            </div>
            <div className="lbl">metric</div>
            <div className="lbl">
              <b>{data.b.run_title ?? data.b.run_id.slice(0, 8)}</b>
              <div>{data.b.status}</div>
            </div>
            {rows.map((r) => (
              <div key={r.label} className="row">
                <div className="val" style={{ textAlign: "right" }}>
                  {r.a}
                </div>
                <div className="lbl">{r.label}</div>
                <div className="val">{r.b}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
