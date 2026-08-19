// Rail các phase của run state machine — derive từ state thật, không timer giả.

const PIPELINE: string[] = [
  "PREFLIGHT",
  "INPUT_VALIDATING",
  "CONTEXT_GATHERING",
  "PLANNING",
  "CODING",
  "VERIFYING",
  "REVIEWING",
  "AWAITING_APPROVAL",
  "COMMITTING",
  "COMPLETED",
];

const LABELS: Record<string, string> = {
  PREFLIGHT: "Preflight",
  INPUT_VALIDATING: "Validate spec",
  CONTEXT_GATHERING: "Context",
  PLANNING: "Plan",
  CODING: "Coding",
  VERIFYING: "Tests",
  REVIEWING: "Review",
  AWAITING_APPROVAL: "Chờ duyệt",
  COMMITTING: "Commit",
  COMPLETED: "Hoàn tất",
};

export function PhaseRail({ phase }: { phase: string }) {
  // REPAIRING hiển thị như đang quay lại CODING
  const effective = phase === "REPAIRING" ? "CODING" : phase;
  const idx = PIPELINE.indexOf(effective);
  return (
    <div className="rail">
      {PIPELINE.map((p, i) => {
        const cls =
          idx >= 0 && i < idx ? "done" : p === effective ? "cur" : "";
        return (
          <span key={p} className={`ph ${cls}`}>
            {LABELS[p]}
            {p === "CODING" && phase === "REPAIRING" ? " (repair)" : ""}
          </span>
        );
      })}
    </div>
  );
}
