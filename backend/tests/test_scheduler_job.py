"""Tests for the scheduler jobs.

`_run_pipeline_job` runs through the run recorder (services.run_recorder), so
the pipeline functions are patched where the recorder imports them, and every
SessionLocal (scheduler's, plus `database.SessionLocal` used by the recorder
and the alert sender) is bound to the test's transactional connection —
commits land on that connection and roll back at teardown.
"""
import logging
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.orm import Session as SASession

import database
import scheduler as scheduler_module
from models import PipelineRun, Setting
from services import run_recorder
from services.pipeline import PipelineSkipResult


def _session_factory_bound_to(db: SASession):
    connection = db.connection()
    return lambda: SASession(bind=connection)


@pytest.fixture(autouse=True)
def _bind_sessions(db: SASession, monkeypatch: pytest.MonkeyPatch):
    factory = _session_factory_bound_to(db)
    monkeypatch.setattr(scheduler_module, "SessionLocal", factory)
    monkeypatch.setattr(database, "SessionLocal", factory)
    db.query(PipelineRun).delete()
    db.flush()


@pytest.fixture
def alerts(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    sent: list[dict] = []
    monkeypatch.setattr(
        scheduler_module, "send_run_alert", lambda **kw: sent.append(kw)
    )
    return sent


def _runs(db: SASession) -> list[PipelineRun]:
    db.expire_all()
    return db.query(PipelineRun).order_by(PipelineRun.started_at).all()


def _success(status: str = "published"):
    post = MagicMock()
    post.status = status
    post.id = None
    result = MagicMock(spec=run_recorder.PipelineSuccessResult)
    result.post = post
    return result


def test_run_pipeline_job_persists_next_run_at(db: SASession, alerts) -> None:
    with patch.object(scheduler_module, "_format_for", return_value="Deep Dive"), patch.object(
        run_recorder, "run_pipeline", return_value=_success()
    ):
        scheduler_module._run_pipeline_job()

    db.expire_all()
    setting = db.query(Setting).filter(Setting.id == 1).one()
    assert setting.next_run_at is not None
    assert setting.next_run_at.tzinfo is not None
    assert setting.next_run_at.weekday() in {0, 3, 4}
    assert setting.next_run_at.hour == 8
    assert setting.next_run_at.minute == 0
    assert alerts == []


def test_failed_fire_is_recorded_alerted_and_swallowed(
    db: SASession, alerts, caplog: object
) -> None:
    """The Dec 7 scenario: the run crashes. The job must not raise, the failure
    must be recorded (surviving the run's rollback), and the admin alerted."""
    def _boom(_db, **_kw):
        raise RuntimeError("Claude response failed GeneratedPost validation")

    with caplog.at_level(logging.ERROR, logger="scheduler"):
        with patch.object(scheduler_module, "_format_for", return_value="Brief"), patch.object(
            run_recorder, "run_pipeline", side_effect=_boom
        ):
            scheduler_module._run_pipeline_job()

    assert any("scheduled pipeline fire failed" in r.message for r in caplog.records)
    [run] = _runs(db)
    assert (run.trigger, run.format, run.outcome) == ("scheduled", "Brief", "failed")
    assert "GeneratedPost validation" in run.error
    assert run.finished_at is not None
    [alert] = alerts
    assert alert["outcome"] == "failed" and alert["format"] == "Brief"
    assert "GeneratedPost validation" in alert["detail"]


def test_failed_fire_still_advances_next_run_at(db: SASession, alerts) -> None:
    setting = db.query(Setting).filter(Setting.id == 1).one()
    setting.next_run_at = None
    db.flush()
    with patch.object(scheduler_module, "_format_for", return_value="Brief"), patch.object(
        run_recorder, "run_pipeline", side_effect=RuntimeError("boom")
    ):
        scheduler_module._run_pipeline_job()

    db.expire_all()
    assert db.query(Setting).filter(Setting.id == 1).one().next_run_at is not None


def test_skipped_fire_is_recorded_and_alerted(db: SASession, alerts) -> None:
    with patch.object(scheduler_module, "_format_for", return_value="Brief"), patch.object(
        run_recorder,
        "run_pipeline",
        return_value=PipelineSkipResult(reason="below_threshold", article_count=0),
    ):
        scheduler_module._run_pipeline_job()

    [run] = _runs(db)
    assert (run.outcome, run.skip_reason) == ("skipped", "below_threshold")
    [alert] = alerts
    assert alert["outcome"] == "skipped"
    assert "below_threshold" in alert["detail"]


def test_successful_fire_is_recorded_without_alert(db: SASession, alerts) -> None:
    with patch.object(scheduler_module, "_format_for", return_value="Deep Dive"), patch.object(
        run_recorder, "run_pipeline", return_value=_success("pending_review")
    ):
        scheduler_module._run_pipeline_job()

    [run] = _runs(db)
    assert (run.trigger, run.outcome) == ("scheduled", "pending_review")
    assert alerts == []


def test_alert_failure_never_breaks_the_job(db: SASession, monkeypatch) -> None:
    monkeypatch.setattr(
        "services.run_alerts.send_email",
        MagicMock(side_effect=RuntimeError("resend down")),
    )
    with patch.object(scheduler_module, "_format_for", return_value="Brief"), patch.object(
        run_recorder, "run_pipeline", side_effect=RuntimeError("boom")
    ):
        scheduler_module._run_pipeline_job()  # must not raise

    [run] = _runs(db)
    assert run.outcome == "failed"


def test_weekday_format_mapping() -> None:
    assert scheduler_module._format_for(0) == "Brief"  # Monday
    assert scheduler_module._format_for(3) == "Deep Dive"  # Thursday
    assert scheduler_module._format_for(4) == "Roundup"  # Friday
    # Unmapped days fall back to Deep Dive.
    assert scheduler_module._format_for(1) == "Deep Dive"


def test_run_pipeline_job_passes_a_format(db: SASession, alerts) -> None:
    with patch.object(scheduler_module, "_format_for", return_value="Deep Dive"), patch.object(
        run_recorder, "run_pipeline", return_value=_success()
    ) as mock_run:
        scheduler_module._run_pipeline_job()

    assert mock_run.call_args.kwargs.get("format") == "Deep Dive"


def test_run_pipeline_job_roundup_branch_calls_run_roundup(db: SASession, alerts) -> None:
    with patch.object(scheduler_module, "_format_for", return_value="Roundup"), patch.object(
        run_recorder, "run_roundup", return_value=_success()
    ) as mock_roundup, patch.object(run_recorder, "run_pipeline") as mock_pipeline:
        scheduler_module._run_pipeline_job()

    assert mock_roundup.call_count == 1
    assert mock_pipeline.call_count == 0
    [run] = _runs(db)
    assert run.format == "Roundup"


def test_publish_scheduled_job_calls_service(db: SASession) -> None:
    """The interval-job wrapper opens a session, calls publish_due_posts."""
    factory = _session_factory_bound_to(db)
    with patch.object(
        scheduler_module, "publish_due_posts", return_value=0
    ) as mock_pub, patch.object(
        scheduler_module, "SessionLocal", side_effect=factory
    ):
        scheduler_module._publish_scheduled_job()

    assert mock_pub.call_count == 1


def test_publish_scheduled_job_logs_when_count_positive(
    db: SASession, caplog: object
) -> None:
    factory = _session_factory_bound_to(db)
    with caplog.at_level(logging.INFO, logger="scheduler"):
        with patch.object(
            scheduler_module, "publish_due_posts", return_value=2
        ), patch.object(scheduler_module, "SessionLocal", side_effect=factory):
            scheduler_module._publish_scheduled_job()

    assert any(
        "scheduled-publisher published 2 post(s)" in rec.message
        for rec in caplog.records
    )


def test_publish_scheduled_job_silent_when_count_zero(
    db: SASession, caplog: object
) -> None:
    factory = _session_factory_bound_to(db)
    with caplog.at_level(logging.INFO, logger="scheduler"):
        with patch.object(
            scheduler_module, "publish_due_posts", return_value=0
        ), patch.object(scheduler_module, "SessionLocal", side_effect=factory):
            scheduler_module._publish_scheduled_job()

    assert not any(
        "scheduled-publisher" in rec.message for rec in caplog.records
    )


def test_publish_scheduled_job_swallows_errors(
    db: SASession, caplog: object
) -> None:
    factory = _session_factory_bound_to(db)

    def _boom(_db):
        raise RuntimeError("publisher blew up")

    with caplog.at_level(logging.ERROR, logger="scheduler"):
        with patch.object(
            scheduler_module, "publish_due_posts", side_effect=_boom
        ), patch.object(scheduler_module, "SessionLocal", side_effect=factory):
            # Must not raise.
            scheduler_module._publish_scheduled_job()

    assert any(
        "scheduled-publisher tick failed" in rec.message for rec in caplog.records
    )


def test_publish_scheduled_job_also_emails_new_posts(db: SASession) -> None:
    """The 30-min tick runs the subscriber email sweep in the same wake-up."""
    factory = _session_factory_bound_to(db)
    with patch.object(scheduler_module, "publish_due_posts", return_value=0), patch.object(
        scheduler_module, "email_new_posts", return_value=0
    ) as mock_email, patch.object(scheduler_module, "SessionLocal", side_effect=factory):
        scheduler_module._publish_scheduled_job()

    assert mock_email.call_count == 1


def test_email_sweep_runs_even_if_publisher_fails(db: SASession) -> None:
    factory = _session_factory_bound_to(db)
    with patch.object(
        scheduler_module, "publish_due_posts", side_effect=RuntimeError("boom")
    ), patch.object(
        scheduler_module, "email_new_posts", return_value=0
    ) as mock_email, patch.object(scheduler_module, "SessionLocal", side_effect=factory):
        scheduler_module._publish_scheduled_job()

    assert mock_email.call_count == 1


def test_run_pipeline_job_emails_new_posts_after_run(db: SASession, alerts) -> None:
    with patch.object(scheduler_module, "_format_for", return_value="Brief"), patch.object(
        run_recorder, "run_pipeline", return_value=_success()
    ), patch.object(
        scheduler_module, "email_new_posts", return_value=0
    ) as mock_email:
        scheduler_module._run_pipeline_job()

    assert mock_email.call_count == 1
