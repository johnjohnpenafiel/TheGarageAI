"use client";

import { useEffect, useState } from "react";

import { listPipelineRuns, type PipelineRun } from "@/lib/api";
import { formatTimeOfDay, formatWeekdayDateUpper } from "@/lib/utils";

import { outcomeStyle, runDetail } from "./run-outcome";

interface RecentRunsProps {
  /** Bump to refetch (e.g. when a run finishes). */
  refreshKey: number;
  limit?: number;
  /** Called with each loaded list (newest first) — the Overview's Last Run
   *  readout uses the newest row. */
  onLoaded?: (runs: PipelineRun[]) => void;
}

/**
 * Run history readout — newest first. Plain-rectangle utility panel (not a
 * post, so no chamfer): one mono row per run with when / format / trigger /
 * outcome, and the error or skip reason underneath when there is one.
 */
export function RecentRuns({ refreshKey, limit = 8, onLoaded }: RecentRunsProps) {
  const [runs, setRuns] = useState<PipelineRun[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const next = await listPipelineRuns(limit);
        if (!cancelled) {
          setRuns(next);
          setFailed(false);
          onLoaded?.(next);
        }
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshKey, limit, onLoaded]);

  if (failed && runs === null) {
    return (
      <p className="font-mono text-[10px] tracking-[0.25em] text-dim uppercase">
        Run history unavailable
      </p>
    );
  }
  if (runs === null) {
    return (
      <p className="font-mono text-[10px] tracking-[0.25em] text-dim uppercase">
        Loading runs…
      </p>
    );
  }
  if (runs.length === 0) {
    return (
      <div
        className="border border-border bg-surface px-5 py-4 font-mono text-[10px] tracking-[0.25em] text-dim uppercase"
        data-testid="recent-runs-empty"
      >
        No runs recorded yet — history starts with the next run.
      </div>
    );
  }

  return (
    <ol
      className="divide-y divide-border-dim border border-border bg-surface"
      data-testid="recent-runs"
    >
      {runs.map((run) => {
        const style = outcomeStyle(run.outcome);
        const detail = runDetail(run);
        return (
          <li
            key={run.id}
            className="flex flex-col gap-1.5 px-5 py-2.5"
            data-testid="recent-run"
            data-outcome={run.outcome}
          >
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[11px] tracking-[0.12em] uppercase">
              <span className="w-[11.5rem] shrink-0 text-muted tabular-nums">
                {formatWeekdayDateUpper(run.started_at)} · {formatTimeOfDay(run.started_at)}
              </span>
              <span className="w-[6.5rem] shrink-0 text-fg">{run.format}</span>
              <span className="w-[5.5rem] shrink-0 text-dim">
                {run.trigger === "scheduled" ? "Sched" : "Manual"}
              </span>
              <span className="font-bold" style={{ color: style.color }}>
                {style.label}
              </span>
              {run.writer_attempts !== null && run.writer_attempts > 1 && (
                <span
                  className="text-warning"
                  title="The writer needed more than one attempt"
                >
                  {run.writer_attempts} tries
                </span>
              )}
            </div>
            {detail && (
              <p
                className="line-clamp-2 font-mono text-[10px] leading-relaxed tracking-[0.06em] break-words text-muted"
                title={detail}
              >
                {detail}
              </p>
            )}
          </li>
        );
      })}
    </ol>
  );
}
