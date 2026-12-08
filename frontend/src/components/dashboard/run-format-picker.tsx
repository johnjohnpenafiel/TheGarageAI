"use client";

import { Button } from "@/components/button";
import type { RunFormat } from "@/lib/api";
import { cn } from "@/lib/utils";

export const RUN_FORMATS: ReadonlyArray<RunFormat> = [
  "Brief",
  "Deep Dive",
  "Roundup",
];

/**
 * The format today's scheduled run makes (Mon Brief / Thu Deep Dive / Fri
 * Roundup), so a manual catch-up after a missed run is one click. Other days
 * default to Deep Dive, the backend's manual default.
 */
export function defaultRunFormat(now: Date = new Date()): RunFormat {
  switch (now.getDay()) {
    case 1:
      return "Brief";
    case 5:
      return "Roundup";
    default:
      return "Deep Dive";
  }
}

interface RunFormatPickerProps {
  value: RunFormat;
  onChange: (next: RunFormat) => void;
  disabled?: boolean;
}

/** Brief / Deep Dive / Roundup segmented choice for a manual pipeline run. */
export function RunFormatPicker({ value, onChange, disabled }: RunFormatPickerProps) {
  return (
    <div
      role="radiogroup"
      aria-label="Run format"
      className="flex flex-wrap gap-2"
    >
      {RUN_FORMATS.map((format) => {
        const isActive = value === format;
        return (
          <Button
            key={format}
            size="sm"
            variant={isActive ? "outline" : "ghost"}
            role="radio"
            aria-checked={isActive}
            disabled={disabled}
            onClick={() => {
              if (!isActive && !disabled) onChange(format);
            }}
            className={cn(!isActive && "bg-surface")}
            data-testid={`run-format-${format.toLowerCase().replace(" ", "-")}`}
          >
            {format}
          </Button>
        );
      })}
    </div>
  );
}
