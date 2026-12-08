# Page — /dashboard (Overview)

- **Sources:** `frontend/src/app/dashboard/page.tsx`, `components/dashboard/overview/*`

## Sections (in order)

```
Overview
├── Missed Run Banner                 ← only when /pipeline/status reports missed_run_at
│                                        (a scheduled 08:00 run that never started);
│                                        destructive-bordered plain rectangle
├── Top Row (Status + Quick Actions side-by-side on desktop, stacked below lg)
│   ├── Status (SectionHeader + StatusList)
│   │   └── Stat Items:
│   │       ├── Posts Published
│   │       ├── Pending Review        ← activates orange when > 0
│   │       ├── Subscribers           ← active subscriber count
│   │       ├── Mode                  ← Auto / Approve Only
│   │       ├── Last Run              ← newest run's outcome (state color) · relative time;
│   │       │                            falls back to settings.last_run_at with no history
│   │       └── Next Run              ← weekday date · time
│   └── Quick Actions
│       ├── Run Format Picker         ← Brief / Deep Dive / Roundup (sm outline = active);
│       │                                defaults to today's scheduled format
│       ├── Run Button                ← primary "Run <format>"; drives started/completed refresh
│       └── Go To Queue Button        ← outline; dims (not hides) when pending = 0
├── Recent Runs (SectionHeader + RecentRuns)
│   └── Run Rows (newest first, last 8) ← when · format · SCHED/MANUAL · outcome
│                                        (state color) · "N tries" when the writer retried;
│                                        error / skip reason line underneath
├── Featured
│   └── Featured Spotlight            ← pinned post readout, or the
│                                        "no post pinned" empty panel
└── Overview Footer                   ← product/version
```

Behavior worth naming: the page polls **Pipeline Status** (fast while running) and refreshes counts and the run list when a run starts and finishes.
