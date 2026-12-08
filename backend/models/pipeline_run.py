import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, SmallInteger, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from database import Base

# Plain strings validated in code (not DB enums) — same stance as the post
# taxonomy: adding a value is a one-line change, not a migration.
RUN_TRIGGERS = ("scheduled", "manual")
RUN_OUTCOMES = ("running", "published", "pending_review", "skipped", "failed")


class PipelineRun(Base):
    """One pipeline run (news or Roundup), scheduled or manual.

    Written in its own session, separate from the pipeline's transaction, so a
    run that crashes — and rolls back everything it generated — still leaves a
    `failed` row behind (the 2026-12-07 Brief left no trace at all)."""

    __tablename__ = "pipeline_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    trigger: Mapped[str] = mapped_column(String, nullable=False)
    format: Mapped[str] = mapped_column(String, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    outcome: Mapped[str] = mapped_column(String, nullable=False, default="running")
    skip_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # How many writer calls the run needed (1 = first try; >1 = the retry
    # kicked in). NULL when the run never reached the writer.
    writer_attempts: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    post_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("posts.id", ondelete="SET NULL"),
        nullable=True,
    )
