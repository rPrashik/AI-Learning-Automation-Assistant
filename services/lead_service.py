"""Validate and manage consented leads for internal callers."""

import sqlite3
import logging

from database import db
from services import email_service
from services.automation_service import (
    LEAD_CREATED, record_activity, record_confirmation_email, record_lead_score,
)
from services.scoring_service import score_lead
from utils.validators import EXPERIENCE_LEVELS, validate_lead

DEFAULT_DUPLICATE_WINDOW_SECONDS = 300
STORAGE_ERROR = "Lead storage is unavailable. Try again later."
LOGGER = logging.getLogger(__name__)


class LeadError(Exception):
    """An enquiry error safe to display to the submitter."""


def submit_lead(
    full_name: str,
    email: str,
    area_of_interest: str,
    *,
    consent: bool,
    phone: str = "",
    enquiry: str = "",
    course_id: int | None = None,
    experience_level: str | None = None,
    enrollment_intent: str = "Just exploring",
    preferred_timeline: str = "Not decided",
    db_path: db.DatabasePath = None,
    duplicate_window_seconds: int = DEFAULT_DUPLICATE_WINDOW_SECONDS,
) -> int:
    """Store a validated enquiry and return its ID."""
    details = validate_lead(full_name, email, area_of_interest, phone, enquiry, consent)
    if experience_level not in (None, *EXPERIENCE_LEVELS):
        raise ValueError("Choose a listed experience level.")
    if course_id is not None and (
        type(course_id) is not int or not 1 <= course_id <= 2**63 - 1
    ):
        raise ValueError("Choose a valid course.")
    score, priority = score_lead(enrollment_intent, preferred_timeline, course_id)
    if (
        type(duplicate_window_seconds) is not int
        or not 0 <= duplicate_window_seconds <= 86_400
    ):
        raise ValueError("Duplicate window must be between 0 and 86,400 seconds.")
    try:
        db.initialize(db_path)
        with db.connection(db_path, write=True) as conn:
            if course_id is not None and db.active_course(conn, course_id) is None:
                raise ValueError("The selected course is no longer available.")
            lead_id = db.insert_if_new(conn, {
                **details, "course_id": course_id, "experience_level": experience_level,
                "enrollment_intent": enrollment_intent, "preferred_timeline": preferred_timeline,
                "lead_score": score, "lead_priority": priority,
            }, duplicate_window_seconds)
            if lead_id is not None:
                record_activity(conn, lead_id, LEAD_CREATED)
                record_lead_score(conn, lead_id, score)
    except (sqlite3.Error, OSError):
        raise LeadError(STORAGE_ERROR) from None
    if lead_id is None:
        raise LeadError("This enquiry was already submitted recently.")

    # The lead and its core activity rows are committed before any network call.
    try:
        email_sent = email_service.send_enquiry_confirmation(lead_id, db_path=db_path)
    except Exception as error:
        email_sent = False
        LOGGER.warning("Enquiry confirmation email failed (%s)", type(error).__name__)
    if email_sent is not None:
        try:
            with db.connection(db_path, write=True) as conn:
                record_confirmation_email(conn, lead_id, email_sent)
        except (sqlite3.Error, OSError, ValueError) as error:
            # Email and lead outcomes are already complete; logging must not invalidate them.
            LOGGER.warning("Enquiry email activity could not be recorded (%s)", type(error).__name__)
    return lead_id


def get_lead(lead_id: int, *, db_path: db.DatabasePath = None) -> dict | None:
    """Return one stored lead for internal use."""
    if type(lead_id) is not int or not 1 <= lead_id <= 2**63 - 1:
        raise ValueError("Lead ID must be a positive SQLite integer.")
    try:
        db.initialize(db_path)
        return db.get_lead(lead_id, db_path)
    except (sqlite3.Error, OSError):
        raise LeadError(STORAGE_ERROR) from None


def list_leads(
    *, limit: int = 20, offset: int = 0, db_path: db.DatabasePath = None
) -> list[dict]:
    """Return a bounded page ordered by descending lead ID."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Page size must be between 1 and 100.")
    if type(offset) is not int or not 0 <= offset <= 2**63 - 1:
        raise ValueError("Offset must be a non-negative SQLite integer.")
    try:
        db.initialize(db_path)
        return db.list_leads(limit, offset, db_path)
    except (sqlite3.Error, OSError):
        raise LeadError(STORAGE_ERROR) from None


def count_leads(*, db_path: db.DatabasePath = None) -> int:
    """Return the number of stored leads for internal use."""
    try:
        db.initialize(db_path)
        return db.count_leads(db_path)
    except (sqlite3.Error, OSError):
        raise LeadError(STORAGE_ERROR) from None
