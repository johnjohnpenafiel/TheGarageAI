from datetime import datetime
from typing import Annotated, Literal, Union
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PipelineRunRequest(BaseModel):
    """Optional body for POST /pipeline/run. Manual runs default to Deep Dive.
    Roundup runs run_roundup (the week's own posts) instead of fresh news."""

    format: Literal["Brief", "Deep Dive", "Roundup"] = "Deep Dive"


class PipelineRunSuccess(BaseModel):
    skipped: Literal[False] = False
    post_id: UUID
    slug: str
    status: str
    publishing_mode: str
    published_at: datetime | None = None


class PipelineRunSkipped(BaseModel):
    skipped: Literal[True] = True
    reason: str
    article_count: int


PipelineRunResponse = Annotated[
    Union[PipelineRunSuccess, PipelineRunSkipped],
    Field(discriminator="skipped"),
]


class PipelineStatusResponse(BaseModel):
    last_run_at: datetime | None = None
    next_run_at: datetime | None = None
    state: Literal["idle", "running"]
    # The most recent scheduled 08:00 slot that has no recorded scheduled run
    # (the job never fired), or None. See routers/pipeline.py.
    missed_run_at: datetime | None = None


class PipelineRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    trigger: str
    format: str
    started_at: datetime
    finished_at: datetime | None = None
    outcome: str
    skip_reason: str | None = None
    error: str | None = None
    writer_attempts: int | None = None
    post_id: UUID | None = None
