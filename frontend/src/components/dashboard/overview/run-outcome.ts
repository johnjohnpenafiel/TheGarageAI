import type { PipelineRun, RunOutcome } from "@/lib/api";

/** Display label + state color per run outcome. State colors are state, never
 *  decoration (Design/README.md → Cockpit). */
export const OUTCOME_STYLE: Record<RunOutcome, { label: string; color: string }> = {
  published: { label: "Published", color: "var(--success)" },
  pending_review: { label: "To Review", color: "var(--accent)" },
  skipped: { label: "Skipped", color: "var(--warning)" },
  failed: { label: "Failed", color: "var(--destructive)" },
  running: { label: "Running", color: "var(--text-secondary)" },
};

export function outcomeStyle(outcome: string): { label: string; color: string } {
  return (
    OUTCOME_STYLE[outcome as RunOutcome] ?? {
      label: outcome.replace("_", " "),
      color: "var(--text-secondary)",
    }
  );
}

/** One-line reason under a run row: the error for failures, the reason for skips. */
export function runDetail(run: PipelineRun): string | null {
  if (run.outcome === "failed") return run.error ?? "Failed (no error recorded)";
  if (run.outcome === "skipped") return run.skip_reason ? `Skipped: ${run.skip_reason}` : null;
  return null;
}
