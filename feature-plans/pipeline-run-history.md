---
status: in-progress
started: 2026-12-07
---
# Feature: pipeline-run-history

## Goal
Every pipeline run — scheduled or manual — leaves a record of what happened,
the dashboard shows it, and a scheduled run that produces no post emails the
admin, so a failure like the Dec 7 Brief can never go unnoticed again.

## Scope
- New `pipeline_runs` table 🔒: id, trigger (scheduled / manual), format,
  started_at, finished_at, outcome (running / published / pending_review /
  skipped / failed), skip reason, error message, writer attempts, post_id (FK, nullable)
- Run record is written in its OWN session/commit, separate from the pipeline's
  transaction — a crashed run rolls back the post but the failure record survives
- Recorded from all three entry points: scheduled news run (Mon/Thu),
  scheduled Roundup (Fri), manual POST /pipeline/run
- Writer attempt count captured (shows when the retry kicked in)
- Admin endpoint GET /pipeline/runs?limit=N (require_api_key + proxy session check)
- Dashboard Overview: "Last run" readout (outcome in state color, format,
  time, error text on failure) + a recent-runs list (last ~10)
- "Missed run" indicator: if next_run_at is >15 min in the past and no run row
  exists for it, the dashboard shows it as missed (covers "job never fired")
- Alert email to ADMIN_EMAIL via the existing Resend sender seam when a
  SCHEDULED run fails or is skipped (both mean no post that day); includes
  format, outcome, error text
- "Run now" format picker: the dashboard button lets the operator choose
  Brief / Deep Dive / Roundup; the /api/pipeline/run proxy forwards the body;
  POST /pipeline/run accepts "Roundup" and dispatches to run_roundup
  (today the button always makes a Deep Dive and the proxy drops any body)
- PLANNING.md + PLANNING-decisions.md updated in the same commit as the migration

## Out of scope
- Alerts for manual runs (the operator sees the result directly)
- Email alert on a "missed run" (job never fired) — dashboard-only; an email
  would need an external watchdog, since the thing that's down is the thing
  that sends (tracked separately on Trello)
- Automatic re-run of a failed scheduled run
- Cost / token / duration analytics, charts, per-section article-count trends
- Run-history pruning (≈3 rows/week; negligible)
- Slack / SMS / push channels — email only

## Success criteria
- A scheduled run that crashes (e.g. writer fails all 3 attempts) leaves a
  `failed` row with the error text, AND the admin gets an email within the same job
- A skipped scheduled run leaves a `skipped` row with the reason + sends an email
- A successful run leaves a row linked to its post, with attempt count
- Dashboard Overview shows the last run's outcome and the recent-runs list,
  matching the Cockpit design language
- If 08:00 UTC passes with no run row, the dashboard flags the run as missed
- Alert email failure never breaks the scheduler job (fail-soft, logged)
- "Run now" with Brief selected produces a Brief (and Roundup a Roundup),
  recorded as a manual run

## Dependencies
- ADMIN_EMAIL already in .env / Render (used by seed_admin) — reused as alert recipient
- RESEND_API_KEY + EMAIL_FROM already configured (email-subscriptions)
- 🔒 Architecture gate: new table + scheduler behavior change + manual-run
  contract change — confirmed by the user 2026-12-07 (plan approval)

## Tasks
- [x] PLANNING.md + PLANNING-decisions.md: pipeline_runs table, alerting, run-record behavior, manual Roundup
- [x] `PipelineRun` model + Alembic migration
- [x] Run-recorder service: start row (own commit) → finish row (own session) on success / skip / failure
- [x] Writer exposes attempt count; recorded on the run
- [x] Wire recorder into scheduler job (news + Roundup) and manual /pipeline/run
- [x] Alert email template + send on scheduled failed/skipped (fail-soft)
- [x] GET /pipeline/runs endpoint + schema
- [x] POST /pipeline/run accepts "Roundup" → run_roundup
- [x] Next.js proxy: forward the run body; add runs proxy route; api.ts clients
- [x] Dashboard "Run now": Brief / Deep Dive / Roundup picker
- [x] Dashboard Overview: Last-run readout + recent-runs list + missed-run flag
- [x] Backend tests: recorder (crash survives rollback), scheduler wiring, alert send/skip, endpoint auth, manual Roundup
- [x] Frontend tests: missed-run logic, outcome rendering, run body forwarded
- [x] Update Design/site-map for the Overview changes

## Verification
- [x] Full backend suite + frontend typecheck/lint/tests green
- [x] Local: force a writer failure → failed row + alert logged (sender seam, no real send)
- [x] Local: dashboard renders last run / recent runs / missed state / format picker (screenshot)
- [ ] Prod after deploy: Thursday's 08:00 Deep Dive appears as a run row on the dashboard
