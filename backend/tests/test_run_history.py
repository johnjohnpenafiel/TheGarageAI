"""Pipeline run history: the recorder, missed-run detection, the endpoints,
and the run-alert email."""
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from database import get_db
from dependencies import require_api_key
from main import app
from models import PipelineRun, Post, User
from routers import pipeline as pipeline_router
from routers.pipeline import find_missed_run
from scheduler import last_scheduled_slot
from services import blog_writer, run_recorder
from services.pipeline import PipelineSkipResult, PipelineSuccessResult

UTC = timezone.utc


@pytest.fixture(autouse=True)
def _empty_runs(db: Session) -> None:
    db.query(PipelineRun).delete()
    db.flush()


def _runs(db: Session) -> list[PipelineRun]:
    db.expire_all()
    return db.query(PipelineRun).order_by(PipelineRun.started_at).all()


def _post(db: Session, status: str = "published") -> Post:
    post = Post(
        slug="a-post",
        title="A post",
        content="body",
        summary="s",
        meta_description="m",
        tags=[],
        publishing_mode="auto",
        status=status,
    )
    db.add(post)
    db.flush()
    return post


# --- recorder -------------------------------------------------------------

def test_success_is_recorded_with_post_and_attempts(db: Session) -> None:
    post = _post(db)

    def fake_run(_db, **_kw):
        blog_writer.last_writer_attempts.set(2)  # the retry kicked in once
        return PipelineSuccessResult(post=post)

    with patch.object(run_recorder, "run_pipeline", side_effect=fake_run):
        recorded = run_recorder.execute_recorded_run(db, trigger="manual", format="Brief")

    [run] = _runs(db)
    assert recorded.run_id == run.id
    assert (run.trigger, run.format, run.outcome) == ("manual", "Brief", "published")
    assert run.post_id == post.id
    assert run.writer_attempts == 2
    assert run.finished_at is not None


def test_skip_is_recorded(db: Session) -> None:
    with patch.object(
        run_recorder,
        "run_roundup",
        return_value=PipelineSkipResult(reason="no_posts_this_week", article_count=0),
    ):
        run_recorder.execute_recorded_run(db, trigger="scheduled", format="Roundup")

    [run] = _runs(db)
    assert (run.outcome, run.skip_reason, run.writer_attempts) == (
        "skipped",
        "no_posts_this_week",
        None,
    )


def test_failure_is_recorded_then_reraised(db: Session) -> None:
    with patch.object(run_recorder, "run_pipeline", side_effect=ValueError("bad output")):
        with pytest.raises(ValueError):
            run_recorder.execute_recorded_run(db, trigger="scheduled", format="Brief")

    [run] = _runs(db)
    assert run.outcome == "failed"
    assert run.error == "ValueError: bad output"


def test_attempt_count_resets_between_runs(db: Session) -> None:
    blog_writer.last_writer_attempts.set(3)  # left over from an earlier run
    with patch.object(
        run_recorder,
        "run_pipeline",
        return_value=PipelineSkipResult(reason="below_threshold", article_count=0),
    ):
        run_recorder.execute_recorded_run(db, trigger="manual", format="Brief")

    assert _runs(db)[0].writer_attempts is None


def test_recorder_outage_never_breaks_the_run(db: Session, monkeypatch) -> None:
    monkeypatch.setattr(run_recorder, "_session", MagicMock(side_effect=RuntimeError("db down")))
    skip = PipelineSkipResult(reason="below_threshold", article_count=0)
    with patch.object(run_recorder, "run_pipeline", return_value=skip):
        recorded = run_recorder.execute_recorded_run(db, trigger="manual", format="Brief")

    assert recorded.result is skip
    assert recorded.run_id is None


def test_long_errors_are_truncated(db: Session) -> None:
    with patch.object(run_recorder, "run_pipeline", side_effect=RuntimeError("x" * 5000)):
        with pytest.raises(RuntimeError):
            run_recorder.execute_recorded_run(db, trigger="manual", format="Brief")

    assert len(_runs(db)[0].error) == run_recorder.MAX_ERROR_CHARS


def test_only_stale_running_rows_are_closed(db: Session) -> None:
    now = datetime.now(UTC)
    stale = PipelineRun(trigger="scheduled", format="Brief", outcome="running",
                        started_at=now - timedelta(hours=1))
    live = PipelineRun(trigger="manual", format="Brief", outcome="running",
                       started_at=now - timedelta(minutes=2))
    db.add_all([stale, live])
    db.flush()

    assert run_recorder.mark_interrupted_runs() == 1
    db.expire_all()
    assert db.get(PipelineRun, stale.id).outcome == "failed"
    assert "interrupted" in db.get(PipelineRun, stale.id).error
    assert db.get(PipelineRun, live.id).outcome == "running"


# --- scheduled slots + missed-run detection --------------------------------

def test_last_scheduled_slot() -> None:
    # Tue Dec 8 2026 10:00 UTC → Mon Dec 7 08:00
    assert last_scheduled_slot(datetime(2026, 12, 8, 10, tzinfo=UTC)) == datetime(
        2026, 12, 7, 8, tzinfo=UTC
    )
    # Thu Dec 10 07:59 → still Mon Dec 7; 08:00 exactly → Thu Dec 10
    assert last_scheduled_slot(datetime(2026, 12, 10, 7, 59, tzinfo=UTC)).day == 7
    assert last_scheduled_slot(datetime(2026, 12, 10, 8, 0, tzinfo=UTC)).day == 10
    # Sun Dec 13 → Fri Dec 11
    assert last_scheduled_slot(datetime(2026, 12, 13, 12, tzinfo=UTC)).day == 11


def _add_run(db: Session, started_at: datetime, trigger: str = "scheduled", outcome: str = "published") -> None:
    db.add(PipelineRun(trigger=trigger, format="Brief", outcome=outcome, started_at=started_at))
    db.flush()


THU_SLOT = datetime(2026, 12, 10, 8, tzinfo=UTC)


def test_no_history_means_nothing_to_judge(db: Session) -> None:
    assert find_missed_run(db, THU_SLOT + timedelta(hours=3)) is None


def test_slot_with_a_scheduled_run_is_not_missed(db: Session) -> None:
    _add_run(db, datetime(2026, 12, 7, 8, 0, 1, tzinfo=UTC))
    _add_run(db, THU_SLOT + timedelta(seconds=2), outcome="failed")  # failed ≠ missed
    assert find_missed_run(db, THU_SLOT + timedelta(hours=3)) is None


def test_slot_without_a_scheduled_run_is_missed(db: Session) -> None:
    _add_run(db, datetime(2026, 12, 7, 8, 0, 1, tzinfo=UTC))
    _add_run(db, THU_SLOT + timedelta(hours=1), trigger="manual")  # manual doesn't count
    assert find_missed_run(db, THU_SLOT + timedelta(hours=3)) == THU_SLOT


def test_grace_period_before_flagging(db: Session) -> None:
    _add_run(db, datetime(2026, 12, 7, 8, 0, 1, tzinfo=UTC))
    # 10 minutes after Thursday's slot: still judging Monday's (which ran).
    assert find_missed_run(db, THU_SLOT + timedelta(minutes=10)) is None


def test_slot_before_first_recorded_run_is_not_judged(db: Session) -> None:
    _add_run(db, datetime(2026, 12, 8, 1, 0, tzinfo=UTC), trigger="manual")  # first-ever row
    assert find_missed_run(db, datetime(2026, 12, 8, 10, tzinfo=UTC)) is None


# --- endpoints --------------------------------------------------------------

@pytest.fixture
def client(db: Session) -> Generator[TestClient, None, None]:
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_api_key] = lambda: None
    pipeline_router._state["value"] = "idle"
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        pipeline_router._state["value"] = "idle"


def test_runs_endpoint_lists_newest_first(client: TestClient, db: Session) -> None:
    now = datetime.now(UTC)
    _add_run(db, now - timedelta(days=3))
    _add_run(db, now - timedelta(days=1), outcome="failed")
    body = client.get("/pipeline/runs?limit=5").json()
    assert [r["outcome"] for r in body] == ["failed", "published"]
    assert set(body[0]) >= {"id", "trigger", "format", "started_at", "outcome", "error",
                            "writer_attempts", "post_id", "skip_reason", "finished_at"}


def test_runs_endpoint_limit_is_bounded(client: TestClient) -> None:
    assert client.get("/pipeline/runs?limit=500").status_code == 422


def test_runs_endpoint_requires_api_key(db: Session) -> None:
    app.dependency_overrides[get_db] = lambda: db
    try:
        assert TestClient(app).get("/pipeline/runs").status_code in (401, 500)
    finally:
        app.dependency_overrides.clear()


def test_manual_roundup_runs_run_roundup_and_is_recorded(client: TestClient, db: Session) -> None:
    skip = PipelineSkipResult(reason="no_posts_this_week", article_count=0)
    with patch.object(run_recorder, "run_roundup", return_value=skip) as roundup, patch.object(
        run_recorder, "run_pipeline"
    ) as news:
        response = client.post("/pipeline/run", json={"format": "Roundup"})

    assert response.status_code == 200
    assert response.json()["skipped"] is True
    assert roundup.call_count == 1 and news.call_count == 0
    [run] = _runs(db)
    assert (run.trigger, run.format, run.outcome) == ("manual", "Roundup", "skipped")


def test_manual_failure_is_recorded_and_not_alerted(client: TestClient, db: Session) -> None:
    with patch.object(run_recorder, "run_pipeline", side_effect=RuntimeError("boom")), patch(
        "services.run_alerts.send_email"
    ) as send:
        with pytest.raises(RuntimeError):
            client.post("/pipeline/run", json={"format": "Brief"})

    [run] = _runs(db)
    assert (run.trigger, run.outcome) == ("manual", "failed")
    assert send.call_count == 0


def test_status_reports_missed_run(client: TestClient, db: Session) -> None:
    _add_run(db, datetime.now(UTC) - timedelta(days=30))
    body = client.get("/pipeline/status").json()
    assert body["missed_run_at"] is not None


# --- alert email -------------------------------------------------------------

def test_alert_goes_to_the_admin_user(db: Session, monkeypatch) -> None:
    from services import run_alerts

    db.query(User).delete()
    db.add(User(email="owner@example.com", hashed_password="x"))
    db.flush()
    outbox: list = []
    monkeypatch.setattr(run_alerts, "send_email", outbox.append)

    run_alerts.send_run_alert(
        format="Brief",
        outcome="failed",
        detail="BlogWriterError: missing meta_description",
        started_at=datetime(2026, 12, 7, 8, tzinfo=UTC),
    )

    [msg] = outbox
    assert msg.to == "owner@example.com"
    assert "Brief" in msg.subject and "failed" in msg.subject
    assert "missing meta_description" in msg.text
    assert "2026-12-07 08:00 UTC" in msg.text
    assert "/dashboard" in msg.html


def test_alert_email_override(db: Session, monkeypatch) -> None:
    from services import run_alerts

    monkeypatch.setenv("ALERT_EMAIL", "alerts@example.com")
    outbox: list = []
    monkeypatch.setattr(run_alerts, "send_email", outbox.append)
    run_alerts.send_run_alert(format="Roundup", outcome="skipped", detail="Skipped: x",
                              started_at=datetime.now(UTC))
    assert outbox[0].to == "alerts@example.com"
    assert "skipped" in outbox[0].text


def test_alert_escapes_error_text(db: Session, monkeypatch) -> None:
    from services import run_alerts

    monkeypatch.setenv("ALERT_EMAIL", "alerts@example.com")
    outbox: list = []
    monkeypatch.setattr(run_alerts, "send_email", outbox.append)
    run_alerts.send_run_alert(format="Brief", outcome="failed", detail="<script>x</script>",
                              started_at=datetime.now(UTC))
    assert "<script>" not in outbox[0].html
