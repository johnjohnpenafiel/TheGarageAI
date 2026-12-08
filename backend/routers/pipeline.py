from datetime import datetime, timedelta, timezone
from typing import Union

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from database import get_db
from dependencies import require_api_key
from models import PipelineRun, Setting
from schemas.pipeline import (
    PipelineRunOut,
    PipelineRunRequest,
    PipelineRunSkipped,
    PipelineRunSuccess,
    PipelineStatusResponse,
)
from scheduler import last_scheduled_slot
from services.pipeline import PipelineSkipResult, PipelineSuccessResult
from services.run_recorder import execute_recorded_run, recent_runs

router = APIRouter(
    prefix="/pipeline",
    tags=["pipeline"],
    dependencies=[Depends(require_api_key)],
)

# Bare module-level flag is intentional: single admin + cron, race window
# is implausible. A threading.Lock wouldn't help under multi-worker either
# — if we ever scale workers, swap this for a DB advisory lock.
_state: dict[str, str] = {"value": "idle"}


@router.post(
    "/run",
    response_model=Union[PipelineRunSuccess, PipelineRunSkipped],
)
def trigger_pipeline_run(
    body: PipelineRunRequest | None = None,
    db: Session = Depends(get_db),
) -> PipelineRunSuccess | PipelineRunSkipped:
    if _state["value"] == "running":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="pipeline already running",
        )
    fmt = (body or PipelineRunRequest()).format
    _state["value"] = "running"
    try:
        result = execute_recorded_run(db, trigger="manual", format=fmt).result
    finally:
        _state["value"] = "idle"

    if isinstance(result, PipelineSkipResult):
        return PipelineRunSkipped(
            reason=result.reason,
            article_count=result.article_count,
        )

    assert isinstance(result, PipelineSuccessResult)
    post = result.post
    return PipelineRunSuccess(
        post_id=post.id,
        slug=post.slug,
        status=post.status,
        publishing_mode=post.publishing_mode,
        published_at=post.published_at,
    )


# Grace before a slot with no run row counts as missed (the job takes a few
# minutes, and APScheduler may fire a little late).
MISSED_RUN_GRACE = timedelta(minutes=15)
# How far either side of a slot a scheduled run row can start and still count
# for it (APScheduler fires late by up to its 1h misfire grace).
_SLOT_WINDOW_BEFORE = timedelta(minutes=5)
_SLOT_WINDOW_AFTER = timedelta(hours=2)


def find_missed_run(db: Session, now: datetime) -> datetime | None:
    """The most recent scheduled slot with no scheduled run recorded for it —
    i.e. the 08:00 job never fired (server down, scheduler dead). A run that
    fired and failed is NOT missed: it has a `failed` row.

    Slots older than the first recorded run are never reported: history only
    exists from this feature's deploy on, so an older slot can't be judged."""
    slot = last_scheduled_slot(now - MISSED_RUN_GRACE)
    first = db.query(PipelineRun.started_at).order_by(PipelineRun.started_at).first()
    if first is None or slot < first[0] - _SLOT_WINDOW_BEFORE:
        return None
    fired = (
        db.query(PipelineRun.id)
        .filter(
            PipelineRun.trigger == "scheduled",
            PipelineRun.started_at >= slot - _SLOT_WINDOW_BEFORE,
            PipelineRun.started_at <= slot + _SLOT_WINDOW_AFTER,
        )
        .first()
    )
    return None if fired else slot


@router.get("/status", response_model=PipelineStatusResponse)
def get_pipeline_status(db: Session = Depends(get_db)) -> PipelineStatusResponse:
    settings = db.query(Setting).filter(Setting.id == 1).one()
    return PipelineStatusResponse(
        last_run_at=settings.last_run_at,
        next_run_at=settings.next_run_at,
        state=_state["value"],
        missed_run_at=find_missed_run(db, datetime.now(timezone.utc)),
    )


@router.get("/runs", response_model=list[PipelineRunOut])
def list_pipeline_runs(
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[PipelineRunOut]:
    """Most recent pipeline runs, newest first."""
    return [PipelineRunOut.model_validate(r) for r in recent_runs(db, limit)]
