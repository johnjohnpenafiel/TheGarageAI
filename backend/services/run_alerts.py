"""Admin alert email when a SCHEDULED run produces no post (failed or skipped).

Recipient: `ALERT_EMAIL` if set, otherwise the single admin user's email (the
`users` row seeded by seed_admin.py) — no new required config. Fail-soft: an
alert that can't be sent is logged and never breaks the scheduler job.
"""
import logging
import os
from datetime import datetime, timezone

import database
from models import User
from services.email_sender import send_email
from services.email_templates import run_alert_email

logger = logging.getLogger(__name__)


def _recipient() -> str | None:
    explicit = os.getenv("ALERT_EMAIL")
    if explicit:
        return explicit
    session = database.SessionLocal()
    try:
        user = session.query(User).order_by(User.created_at).first()
        return user.email if user else None
    finally:
        session.close()


def send_run_alert(*, format: str, outcome: str, detail: str, started_at: datetime) -> None:
    try:
        to = _recipient()
        if not to:
            logger.warning("run alert not sent: no ALERT_EMAIL and no admin user")
            return
        stamp = started_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        send_email(
            run_alert_email(
                to, format=format, outcome=outcome, detail=detail, started_at=stamp
            )
        )
        logger.info("run alert sent (format=%s, outcome=%s)", format, outcome)
    except Exception:
        logger.exception("run alert failed to send (format=%s, outcome=%s)", format, outcome)
