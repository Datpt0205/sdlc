"use client";

// Screen 3 — Run Cockpit (PLAN.md §17.3): plan | activity | context,
// acceptance traceability, changes, tests, approval gate.

import { useQuery, useQueryClient, useMutation } from "@tanstack/react-query";
import { use, useCallback, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { useRunEvents } from "@/lib/useRunEvents";
import { PhaseRail } from "@/components/PhaseRail";
import { Timeline } from "@/components/Timeline";
import { DiffPanel } from "@/components/DiffPanel";
import { ApprovalPanel, BlockedPanel } from "@/components/ApprovalPanel";
import { ReviewPanel } from "@/components/ReviewPanel";
import type { RunEvent } from "@/lib/types";

const AC_ICON: Record<string, string> = {
  pending: "…",
  implemented: "✓",
  tested: "✓",
  failed: "✗",
  pass: "✓",
  warning: "!",
  block: "✗",
};

export default function RunCockpit({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const qc = useQueryClient();
  const [showDiff, setShowDiff] = useState(false);

  const { data: detail, error } = useQuery({
    queryKey: ["run", id],
    queryFn: () => api.getRun(id),
    refetchInterval: 5000,
  });

  const onStale = useCallback(() => {
    qc.invalidateQueries({ queryKey: ["run", id] });
  }, [qc, id]);
  const events = useRunEvents(id, onStale);

  const cancel = useMutation({
    mutationFn: () => api.cancelRun(id),
    onSuccess: onStale,
  });

  const testEvents = useMemo(
    () =>
      events.filter((e: RunEvent) =>
        ["test.completed", "test.failed"].includes(e.type),
      ),
    [events],
  );
  const changedFiles = useMemo(() => {
    const latest = [...events]
      .reverse()
      .find((e) => e.type === "git.diff_updated");
    return (
      (latest?.payload.files as { path: string; change_type: string }[]) ?? []
    );
  }, [events]);
  const usage = useMemo(
    () => [...events].reverse().find((e) => e.type === "coding.usage")?.payload,
    [events],
  );

  if (error)
    return <div className="failed-box">{(error as Error).message}</div>;
  if (!detail) return <p className="muted">Đang tải run…</p>;

  const run = detail.run;
  const pendingApproval = detail.approvals.find((a) => a.status === "PENDING");
  const active = ["PENDING", "RUNNING", "AWAITING_APPROVAL", "BLOCKED"].includes(
    run.status,
  );

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <h1 style={{ margin: 0 }}>
          {run.run_title ?? `Run ${run.id.slice(0, 8)}`}
        </h1>
        <span className={`pill ${run.status}`}>{run.status}</span>
        <span className="spacer" />
        {active && (
          <button
            className="danger"
            disabled={cancel.isPending}
            onClick={() => cancel.mutate()}
          >
            Cancel Run
          </button>
        )}
      </div>
      <p className="muted" style={{ margin: "4px 0 0" }}>
        <code>{run.repository_path}</code> · base <code>{run.base_branch}</code>
        {run.branch_name && (
          <>
            {" "}
            → <code>{run.branch_name}</code>
          </>
        )}{" "}
        · spec <code>{detail.spec_sha256.slice(0, 12)}</code>
        {detail.repair_loops_used > 0 &&
          ` · repair loops: ${detail.repair_loops_used}`}
      </p>
      <PhaseRail phase={run.phase} />

      {run.status === "BLOCKED" && <BlockedPanel detail={detail} />}
      {run.status === "FAILED" && (
        <div className="failed-box">
          <b>Run thất bại:</b> <code>{run.error_code}</code> — xem event cuối
          trong nhật ký để biết chi tiết.
        </div>
      )}
      {pendingApproval && run.status === "AWAITING_APPROVAL" && (
        <ApprovalPanel detail={detail} pending={pendingApproval} />
      )}
      {run.status === "COMPLETED" && (
        <div className="card" style={{ borderColor: "var(--green)" }}>
          <b>Hoàn tất.</b> Commit <code>{run.commit_sha?.slice(0, 12)}</code>{" "}
          trên branch <code>{run.branch_name}</code> (worktree cô lập —
          repo gốc không bị đụng).
        </div>
      )}

      <div className="cockpit">
        {/* ── PLAN + ACCEPTANCE ── */}
        <div>
          <div className="card">
            <h2>Plan</h2>
            {detail.plan_items.length === 0 && (
              <p className="muted">Chưa lập plan.</p>
            )}
            {detail.plan_items.map((it) => (
              <div key={it.id} className="plan-item">
                <span className="tag tool">{it.id}</span>
                <span>{it.title}</span>
                <span className="refs">
                  {it.acceptance_refs.map((r) => (
                    <span key={r} className="tag phase" style={{ marginLeft: 4 }}>
                      {r}
                    </span>
                  ))}
                </span>
              </div>
            ))}
          </div>
          <div className="card">
            <h2>Acceptance</h2>
            {detail.acceptance.length === 0 && (
              <p className="muted">Chưa trích được acceptance criteria.</p>
            )}
            {detail.acceptance.map((ac) => (
              <div key={ac.acceptance_ref} className="ac-row">
                <b>{ac.acceptance_ref}</b>
                <span style={{ flex: 1 }}>{ac.text}</span>
                <span
                  className={`tag ${ac.implementation_status === "implemented" ? "ok" : "run"}`}
                  title="implementation"
                >
                  {AC_ICON[ac.implementation_status] ?? "…"} impl
                </span>
                <span
                  className={`tag ${ac.test_status === "tested" ? "ok" : ac.test_status === "failed" ? "err" : "run"}`}
                  title="test"
                >
                  {AC_ICON[ac.test_status] ?? "…"} test
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* ── ACTIVITY ── */}
        <div>
          <div className="card">
            <div style={{ display: "flex", alignItems: "baseline", gap: 10 }}>
              <h2 style={{ margin: 0 }}>Agent activity</h2>
              <span className="muted">
                mới nhất trên cùng · bấm dòng xem chi tiết · {events.length} events
              </span>
            </div>
            <div style={{ marginTop: 10 }}>
              <Timeline events={events} />
            </div>
          </div>
        </div>

        {/* ── CONTEXT ── */}
        <div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Kết quả bàn giao</h3>
            <div className="kv">
              <span className="k">Verification</span>
              <span className="v">
                <span className={`tag ${detail.verification_passed ? "ok" : "run"}`}>
                  {detail.verification_passed ? "PASS" : "chưa"}
                </span>
              </span>
            </div>
            <div className="kv">
              <span className="k">Tests</span>
              <span className="v">
                {testEvents.length === 0
                  ? "—"
                  : String(
                      testEvents[testEvents.length - 1].payload.summary ?? "",
                    )}
              </span>
            </div>
            <div className="kv">
              <span className="k">Commit</span>
              <span className="v">
                <code>{run.commit_sha?.slice(0, 10) ?? "—"}</code>
              </span>
            </div>
            {usage != null && (
              <div className="kv">
                <span className="k">Coding turns</span>
                <span className="v">{String(usage.turns ?? "—")}</span>
              </div>
            )}
          </div>

          <div className="card">
            <h3 style={{ marginTop: 0 }}>
              Changes{" "}
              <button
                style={{ float: "right", padding: "3px 12px", fontSize: "0.8em" }}
                onClick={() => setShowDiff(!showDiff)}
              >
                {showDiff ? "Ẩn diff" : "Review Diff"}
              </button>
            </h3>
            {changedFiles.length === 0 && (
              <p className="muted">Chưa có thay đổi.</p>
            )}
            {changedFiles.map((f) => (
              <div key={f.path} className="kv">
                <span className="k">{f.change_type}</span>
                <span className="v">
                  <code>{f.path}</code>
                </span>
              </div>
            ))}
          </div>

          <ReviewPanel events={events} />

          {detail.figma_url && (
            <div className="card">
              <h3 style={{ marginTop: 0 }}>Design context</h3>
              <a href={detail.figma_url} target="_blank" rel="noreferrer">
                Figma design ↗
              </a>
            </div>
          )}
        </div>
      </div>

      {showDiff && (
        <div className="card">
          <h2>Diff</h2>
          <DiffPanel runId={id} />
        </div>
      )}
    </div>
  );
}
