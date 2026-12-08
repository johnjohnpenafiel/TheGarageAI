"""APScheduler in-process cron — fires the pipeline Mon / Thu / Fri at 08:00 UTC.

We use `AsyncIOScheduler` because FastAPI/uvicorn already runs an asyncio
event loop; the scheduler hooks into it and shuts down cleanly from the
lifespan handler in `main.py`. The cron job itself is sync (it calls the
sync `run_pipeline`), so APScheduler dispatches it through its thread
executor — the event loop stays unblocked.

`run_pipeline` is responsible for `settings.last_run_at`. The scheduler
owns `settings.next_run_at` — that field is schedule-derived and the
manual `POST /pipeline/run` route shouldn't be touching it.
"""
import logging
import time
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from database import SessionLocal
from models import Setting
from services.pipeline import PipelineSkipResult
from services.publisher import publish_due_posts
from services.run_alerts import send_run_alert
from services.run_recorder import describe_error, execute_recorded_run, mark_interrupted_runs
from services.subscriber_emailer import email_new_posts

logger = logging.getLogger(__name__)

_CRON_DAYS_OF_WEEK = "mon,thu,fri"
_CRON_HOUR = 8
_CRON_MINUTE = 0
_FIRE_WEEKDAYS = {0, 3, 4}  # Monday, Thursday, Friday

# Each firing day generates a specific format. Friday's Roundup reads the
# week's own posts (run_roundup), not fresh news. Unmapped days → Deep Dive.
WEEKDAY_FORMATS: dict[int, str] = {0: "Brief", 3: "Deep Dive", 4: "Roundup"}


def _format_for(weekday: int) -> str:
    return WEEKDAY_FORMATS.get(weekday, "Deep Dive")

scheduler: AsyncIOScheduler | None = None


def compute_next_run_at(now: datetime) -> datetime:
    """Next Mon/Thu at 08:00 UTC strictly after `now` (same-day if before 08:00)."""
    today_at_8 = now.astimezone(timezone.utc).replace(
        hour=_CRON_HOUR, minute=_CRON_MINUTE, second=0, microsecond=0
    )
    if now < today_at_8 and now.weekday() in _FIRE_WEEKDAYS:
        return today_at_8
    for offset in range(1, 8):
        candidate = today_at_8 + timedelta(days=offset)
        if candidate.weekday() in _FIRE_WEEKDAYS:
            return candidate
    raise RuntimeError("unreachable: a Mon or Thu must exist within 7 days")


def last_scheduled_slot(now: datetime) -> datetime:
    """Most recent Mon/Thu/Fri 08:00 UTC at or before `now`."""
    today_at_8 = now.astimezone(timezone.utc).replace(
        hour=_CRON_HOUR, minute=_CRON_MINUTE, second=0, microsecond=0
    )
    for offset in range(0, 8):
        candidate = today_at_8 - timedelta(days=offset)
        if candidate <= now and candidate.weekday() in _FIRE_WEEKDAYS:
            return candidate
    raise RuntimeError("unreachable: a fire day must exist within 7 days")


def _persist_next_run_at(when: datetime) -> None:
    db = SessionLocal()
    try:
        settings = db.query(Setting).filter(Setting.id == 1).one()
        settings.next_run_at = when
        db.commit()
    finally:
        db.close()


def _run_pipeline_job() -> None:
    """Cron entry point. Never propagates — keeps the scheduler thread alive.

    Every fire is recorded in `pipeline_runs` (execute_recorded_run). A fire
    that produces no post — failed or skipped — emails the admin, so a missed
    day is never silent again (2026-12-07)."""
    started = time.monotonic()
    started_at = datetime.now(timezone.utc)
    fmt = _format_for(started_at.weekday())
    logger.info("scheduled pipeline fire starting (format=%s)", fmt)
    try:
        db = SessionLocal()
        try:
            # Roundup reads the week's posts; other formats fetch fresh news.
            recorded = execute_recorded_run(db, trigger="scheduled", format=fmt)
        finally:
            db.close()

        result = recorded.result
        logger.info(
            "scheduled pipeline fire complete (duration=%.2fs, result=%s)",
            time.monotonic() - started,
            type(result).__name__,
        )
        if isinstance(result, PipelineSkipResult):
            send_run_alert(
                format=fmt,
                outcome="skipped",
                detail=f"Skipped: {result.reason}",
                started_at=started_at,
            )
    except Exception as exc:
        logger.exception("scheduled pipeline fire failed")
        send_run_alert(
            format=fmt,
            outcome="failed",
            detail=describe_error(exc),
            started_at=started_at,
        )

    # Advance next_run_at after every fire, failed or not — the cron fires on
    # its schedule regardless, and run history (not a stale next_run_at) is now
    # how a failure shows up.
    try:
        _persist_next_run_at(compute_next_run_at(datetime.now(timezone.utc)))
    except Exception:
        logger.exception("failed to persist next_run_at after fire")

    # An auto-mode run publishes immediately — email it now rather than on the
    # next 30-min tick, while the DB is already awake.
    _email_new_posts()


def _email_new_posts() -> None:
    """Send any unsent published posts to subscribers. Never propagates."""
    try:
        db = SessionLocal()
        try:
            count = email_new_posts(db)
            if count > 0:
                logger.info("subscriber-emailer emailed %d post(s)", count)
        finally:
            db.close()
    except Exception:
        logger.exception("subscriber-emailer failed")


def _close_interrupted_runs() -> None:
    """Close runs stuck in `running` (process died mid-run). Never propagates."""
    try:
        closed = mark_interrupted_runs()
        if closed:
            logger.warning("closed %d interrupted pipeline run(s)", closed)
    except Exception:
        logger.warning("failed to close interrupted runs", exc_info=True)


def _publish_scheduled_job() -> None:
    """Interval-job entry point. Flips due posts to published, then emails any
    unsent published posts (covers manual publishes too). Silent on no-op."""
    try:
        db = SessionLocal()
        try:
            count = publish_due_posts(db)
            if count > 0:
                logger.info("scheduled-publisher published %d post(s)", count)
        finally:
            db.close()
    except Exception:
        logger.exception("scheduled-publisher tick failed")

    _close_interrupted_runs()

    # Same tick, same DB wake-up — no separate interval job, so Neon can
    # still autosuspend between ticks.
    _email_new_posts()


def start_scheduler() -> None:
    global scheduler
    if scheduler is not None and scheduler.running:
        logger.warning("start_scheduler called but scheduler is already running")
        return

    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        _run_pipeline_job,
        CronTrigger(
            day_of_week=_CRON_DAYS_OF_WEEK,
            hour=_CRON_HOUR,
            minute=_CRON_MINUTE,
            timezone="UTC",
        ),
        id="pipeline-cron",
        replace_existing=True,
        coalesce=True,
        misfire_grace_time=3600,
    )
    scheduler.add_job(
        _publish_scheduled_job,
        # 30-min interval (not 1-min) so Neon's serverless Postgres can
        # autosuspend between ticks. A 1-min poll kept the DB awake 24/7,
        # burning the free-tier compute allowance in ~16 days. Scheduled
        # posts going live within 30 min of their time is fine at our cadence.
        IntervalTrigger(minutes=30),
        id="scheduled-publisher",
        replace_existing=True,
        coalesce=True,
        misfire_grace_time=300,
    )
    scheduler.start()

    for job in scheduler.get_jobs():
        logger.info(
            "scheduler job registered: id=%s next_run_time=%s",
            job.id,
            job.next_run_time,
        )

    try:
        _persist_next_run_at(compute_next_run_at(datetime.now(timezone.utc)))
        logger.info("next_run_at persisted on boot")
    except Exception:
        # DB may not be ready on first boot; the next scheduled fire heals it.
        logger.warning("failed to persist next_run_at on boot", exc_info=True)

    _close_interrupted_runs()


def shutdown_scheduler() -> None:
    global scheduler
    if scheduler is None:
        return
    scheduler.shutdown(wait=False)
    scheduler = None
