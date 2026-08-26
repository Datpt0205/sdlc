"use client";

// Human-in-the-loop gate (PLAN.md §52, ADR-008) — approval card đủ evidence.

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";
import type { Approval, RunDetail } from "@/lib/types";

export function ApprovalPanel({
  detail,
  pending,
}: {
  detail: RunDetail;
  pending: Approval;
}) {
  const qc = useQueryClient();
  const runId = detail.run.id;
  const [feedback, setFeedback] = useState("");
  const [showReject, setShowReject] = useState(false);

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["run", runId] });
    qc.invalidateQueries({ queryKey: ["diff", runId] });
  };
  const approve = useMutation({
    mutationFn: () => api.resolveApproval(runId, pending.id, "approve"),
    onSuccess: invalidate,
  });
  const reject = useMutation({
    mutationFn: () => api.resolveApproval(runId, pending.id, "reject", feedback),
    onSuccess: invalidate,
  });

  const p = pending.request_payload;
  const willPush = pending.action === "CREATE_PR";
  const willCreatePr = willPush && p.create_pr === true;
  return (
    <div className="approval-box">
      <h3 style={{ marginTop: 0 }}>
        {willCreatePr
          ? "Chờ duyệt: commit + push + tạo pull request"
          : willPush
            ? "Chờ duyệt: commit + push"
            : "Chờ duyệt: commit"}
      </h3>
      <div className="kv">
        <span className="k">Branch</span>
        <span className="v">
          <code>{String(p.branch ?? detail.run.branch_name ?? "—")}</code>
        </span>
      </div>
      <div className="kv">
        <span className="k">Files</span>
        <span className="v">{String(p.files ?? "?")}</span>
      </div>
      <div className="kv">
        <span className="k">Diff</span>
        <span className="v">
          +{String(p.additions ?? 0)} / -{String(p.deletions ?? 0)}
        </span>
      </div>
      <div className="kv">
        <span className="k">Tests</span>
        <span className="v">
          <span className={`tag ${detail.verification_passed ? "ok" : "err"}`}>
            {String(p.tests ?? (detail.verification_passed ? "PASS" : "?"))}
          </span>
        </span>
      </div>
      {willPush && (
        <>
          <div className="kv">
            <span className="k">Remote</span>
            <span className="v">
              <code>{String(p.remote ?? "— thiếu remote origin —")}</code>
            </span>
          </div>
          <div className="kv">
            <span className="k">PR base</span>
            <span className="v">
              <code>{String(p.pr_base ?? detail.run.base_branch)}</code>
            </span>
          </div>
        </>
      )}
      {(approve.error ?? reject.error) && (
        <p style={{ color: "var(--err)" }}>
          {((approve.error ?? reject.error) as Error).message}
        </p>
      )}
      <div className="actions">
        <button
          className="primary"
          disabled={approve.isPending || reject.isPending}
          onClick={() => approve.mutate()}
        >
          {approve.isPending
            ? "Đang thực hiện…"
            : willCreatePr
              ? "Duyệt: commit + push + PR"
              : willPush
                ? "Duyệt: commit + push"
                : "Duyệt & commit"}
        </button>
        <button className="danger" onClick={() => setShowReject(!showReject)}>
          Từ chối kèm góp ý
        </button>
      </div>
      {showReject && (
        <div style={{ marginTop: 10 }}>
          <textarea
            rows={3}
            placeholder="Vì sao từ chối? Feedback này sẽ thành repair task cho coding agent."
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
          />
          <button
            className="danger"
            style={{ marginTop: 8 }}
            disabled={reject.isPending || !feedback.trim()}
            onClick={() => reject.mutate()}
          >
            {reject.isPending ? "Đang gửi…" : "Xác nhận từ chối"}
          </button>
        </div>
      )}
    </div>
  );
}

export function BlockedPanel({ detail }: { detail: RunDetail }) {
  const qc = useQueryClient();
  const runId = detail.run.id;
  const [specPath, setSpecPath] = useState("");
  const resume = useMutation({
    mutationFn: () => api.resolveInputs(runId, specPath || null),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["run", runId] }),
  });
  return (
    <div className="blocked-box">
      <h3 style={{ marginTop: 0 }}>Run bị chặn — cần human bổ sung input</h3>
      <p>
        Lý do: <code>{detail.run.blocked_reason ?? "unknown"}</code>
      </p>
      <p className="muted">
        Hệ thống không tự invent requirement (ADR-006). Bổ sung spec/artifact rồi
        resume — run tiếp tục từ safe state đã persist.
      </p>
      <label>
        Spec path mới <span className="opt">(bỏ trống nếu giữ spec cũ)</span>
        <input
          value={specPath}
          onChange={(e) => setSpecPath(e.target.value)}
          placeholder="C:\...\spec.md"
        />
      </label>
      {resume.error && (
        <p style={{ color: "var(--err)" }}>{(resume.error as Error).message}</p>
      )}
      <button
        className="primary"
        style={{ marginTop: 10 }}
        disabled={resume.isPending}
        onClick={() => resume.mutate()}
      >
        {resume.isPending ? "Đang resume…" : "Resume Run"}
      </button>
    </div>
  );
}
