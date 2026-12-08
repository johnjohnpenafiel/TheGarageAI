import { formatTimeOfDay, formatWeekdayDateUpper } from "@/lib/utils";

/**
 * Loud readout for a scheduled run that never fired (backend down, scheduler
 * dead). A run that fired and failed is NOT this — it shows in the run list
 * and emails the admin. This case can't email (the thing that's down is the
 * thing that sends), so the dashboard is where it surfaces.
 */
export function MissedRunBanner({ missedAt }: { missedAt: string }) {
  return (
    <div
      role="alert"
      className="flex flex-col gap-1.5 border border-destructive bg-surface px-5 py-4"
      data-testid="missed-run-banner"
    >
      <p className="font-mono text-[11px] font-bold tracking-[0.25em] text-destructive uppercase">
        Missed run — {formatWeekdayDateUpper(missedAt)} · {formatTimeOfDay(missedAt)}
      </p>
      <p className="font-mono text-[10px] leading-relaxed tracking-[0.12em] text-muted uppercase">
        The scheduled run never started. Check the backend on Render, then use
        Run now to catch up.
      </p>
    </div>
  );
}
