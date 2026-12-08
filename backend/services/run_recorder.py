"""Pipeline run history — one `pipeline_runs` row per run.

`execute_recorded_run` wraps a news run (Brief / Deep Dive) or a Roundup:

1. a `running` row is inserted and committed in its OWN session before the run;
2. the run executes in the caller's session (its single all-or-nothing commit);
3. the row is finished in a fresh session — published / pending_review /
   skipped / failed, with the error text and the writer's attempt count.

Separate sessions are the point: a crashed run rolls back everything it
generated, but the failure record survives (the 2026-12-07 Brief crashed and
left no trace). Recording itself is fail-soft — a history write that fails is
logged and never breaks or masks the run.
"""
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

import database
from models import PipelineRun
from services import blog_writer
from services.pipeline import (
    PipelineResult,
    PipelineSkipResult,
    PipelineSuccessResult,
    run_pipeline,
    run_roundup,
)

logger = logging.getLogger(__name__)

# Longest error text kept on a run row (tracebacks stay in the logs).
MAX_ERROR_CHARS = 2000


@dataclass
class RecordedRun:
    run_id: uuid.UUID | None
    result: PipelineResult


def _session() -> Session:
    # Looked up at call time so tests can point it at their transaction.
    return database.SessionLocal()


def _start(trigger: str, fmt: str) -> uuid.UUID | None:
    try:
        session = _session()
        try:
            run = PipelineRun(trigger=trigger, format=fmt, outcome="running")
            session.add(run)
            session.commit()
            return run.id
        finally:
            session.close()
    except Exception:
        logger.exception("run-recorder: could not record run start")
        return None


def _finish(run_id: uuid.UUID | None, **fields: object) -> None:
    if run_id is None:
        return
    try:
        session = _session()
        try:
            run = session.get(PipelineRun, run_id)
            if run is None:
                return
            for name, value in fields.items():
                setattr(run, name, value)
            run.finished_at = datetime.now(timezone.utc)
            run.writer_attempts = blog_writer.last_writer_attempts.get()
            session.commit()
        finally:
            session.close()
    except Exception:
        logger.exception("run-recorder: could not record run finish (run_id=%s)", run_id)


def describe_error(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"
    return text[:MAX_ERROR_CHARS]


def execute_recorded_run(db: Session, *, trigger: str, format: str) -> RecordedRun:
    """Run the pipeline for `format` (Roundup → run_roundup, else run_pipeline)
    and record it. Exceptions from the run are recorded, then re-raised."""
    blog_writer.last_writer_attempts.set(None)
    run_id = _start(trigger, format)
    try:
        if format == "Roundup":
            result = run_roundup(db)
        else:
            result = run_pipeline(db, format=format)
    except Exception as exc:
        _finish(run_id, outcome="failed", error=describe_error(exc))
        raise

    if isinstance(result, PipelineSkipResult):
        _finish(run_id, outcome="skipped", skip_reason=result.reason)
    elif isinstance(result, PipelineSuccessResult):
        _finish(run_id, outcome=result.post.status, post_id=result.post.id)
    return RecordedRun(run_id=run_id, result=result)


# A run takes a few minutes; one still `running` after this long belonged to a
# process that died mid-run (deploy, crash). The window also keeps a new
# instance booting during a deploy from closing a run the old one is still on.
STALE_RUN_AFTER = timedelta(minutes=30)


def mark_interrupted_runs() -> int:
    """Close out runs stuck in `running` past STALE_RUN_AFTER as failed, so they
    don't hang in the dashboard forever. Called on boot and on every
    scheduled-publisher tick. Returns how many rows were closed."""
    session = _session()
    try:
        now = datetime.now(timezone.utc)
        runs = (
            session.query(PipelineRun)
            .filter(
                PipelineRun.outcome == "running",
                PipelineRun.started_at < now - STALE_RUN_AFTER,
            )
            .all()
        )
        for run in runs:
            run.outcome = "failed"
            run.error = "interrupted: the run never finished (server restarted or crashed)"
            run.finished_at = now
        session.commit()
        return len(runs)
    finally:
        session.close()


def recent_runs(db: Session, limit: int) -> list[PipelineRun]:
    return (
        db.query(PipelineRun)
        .order_by(PipelineRun.started_at.desc())
        .limit(limit)
        .all()
    )
