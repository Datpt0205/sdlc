"use client";

// Diff viewer nhẹ — tô màu +/- theo dòng.

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

export function DiffPanel({ runId }: { runId: string }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["diff", runId],
    queryFn: () => api.getDiff(runId),
  });
  if (isLoading) return <p className="muted">Đang tải diff…</p>;
  if (error) return <p className="muted">Không tải được diff.</p>;
  if (!data || !data.text.trim())
    return <p className="muted">Diff trống (đã commit hoặc chưa có thay đổi).</p>;
  return (
    <div>
      <p className="muted">
        {data.files.length} files · <span style={{ color: "var(--green-dark)" }}>+{data.additions}</span>{" "}
        / <span style={{ color: "var(--err)" }}>-{data.deletions}</span>
      </p>
      <div className="diff">
        {data.text.split("\n").map((line, i) => {
          const cls = line.startsWith("+")
            ? "add"
            : line.startsWith("-")
              ? "del"
              : line.startsWith("@@")
                ? "hunk"
                : "";
          return (
            <div key={i} className={cls}>
              {line || " "}
            </div>
          );
        })}
      </div>
    </div>
  );
}
