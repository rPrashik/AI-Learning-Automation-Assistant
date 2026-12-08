"""Record successful lead events and provide internal activity queries."""

import sqlite3
from datetime import UTC, datetime

from database import db
from services.scoring_service import lead_priority

LEAD_CREATED = "LEAD_CREATED"
LEAD_SCORED = "LEAD_SCORED"
LEAD_STATUS_UPDATED = "LEAD_STATUS_UPDATED"
ENQUIRY_CONFIRMATION_EMAIL_SENT = "ENQUIRY_CONFIRMATION_EMAIL_SENT"
ENQUIRY_CONFIRMATION_EMAIL_FAILED = "ENQUIRY_CONFIRMATION_EMAIL_FAILED"
ACTIVITY_ERROR = "Activity storage is unavailable. Try again later."


class ActivityError(Exception):
    """A safe error raised by internal activity queries."""


def record_activity(
    conn: sqlite3.Connection, lead_id: int, event_type: str
) -> None:
    """Record an allowed event within the caller's write transaction."""
    if event_type != LEAD_CREATED:
        raise ValueError("Unsupported activity event type.")
    db.insert_activity(
        conn, lead_id, event_type, "Lead created.", datetime.now(UTC).isoformat()
    )


def list_activities(
    *,
    limit: int = 20,
    offset: int = 0,
    lead_id: int | None = None,
    db_path: db.DatabasePath = None,
) -> list[dict]:
    """Return a page of recent events, optionally filtered by lead ID."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Page size must be between 1 and 100.")
    if type(offset) is not int or not 0 <= offset <= 2**63 - 1:
        raise ValueError("Offset must be a non-negative SQLite integer.")
    if lead_id is not None and (
        type(lead_id) is not int or not 1 <= lead_id <= 2**63 - 1
    ):
        raise ValueError("Lead ID must be a positive SQLite integer.")
    try:
        db.initialize(db_path)
        return db.list_activities(limit, offset, db_path, lead_id=lead_id)
    except (sqlite3.Error, OSError):
        raise ActivityError(ACTIVITY_ERROR) from None


def record_lead_score(conn: sqlite3.Connection, lead_id: int, score: int) -> None:
    """Record the rule result without copying any contact details."""
    db.insert_activity(
        conn, lead_id, LEAD_SCORED, f"Lead scored {score}/100 ({lead_priority(score)} priority).",
        datetime.now(UTC).isoformat(),
    )


def record_confirmation_email(conn: sqlite3.Connection, lead_id: int, sent: bool) -> None:
    """Record a generic delivery outcome without copying customer information."""
    if type(sent) is not bool:
        raise ValueError("Email delivery status must be true or false.")
    event_type, description = (
        (ENQUIRY_CONFIRMATION_EMAIL_SENT, "Enquiry confirmation email sent.")
        if sent else
        (ENQUIRY_CONFIRMATION_EMAIL_FAILED, "Enquiry confirmation email failed.")
    )
    db.insert_activity(conn, lead_id, event_type, description, datetime.now(UTC).isoformat())


def record_status_change(
    conn: sqlite3.Connection, lead_id: int, previous: str, status: str
) -> None:
    """Record only allowed status values within the update transaction."""
    if previous not in db.LEAD_STATUSES or status not in db.LEAD_STATUSES:
        raise ValueError("Unsupported lead status.")
    db.insert_activity(
        conn, lead_id, LEAD_STATUS_UPDATED,
        f"Lead status changed from {previous} to {status}.",
        datetime.now(UTC).isoformat(),
    )


def count_activities(*, db_path: db.DatabasePath = None) -> int:
    """Return the total activity count for internal use."""
    try:
        db.initialize(db_path)
        return db.count_activities(db_path)
    except (sqlite3.Error, OSError):
        raise ActivityError(ACTIVITY_ERROR) from None
