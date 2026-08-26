import { phaseLabel } from "@/lib/labels";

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
            {phaseLabel(p)}
            {p === "CODING" && phase === "REPAIRING" ? " (repair)" : ""}
          </span>
        );
      })}
    </div>
  );
}
