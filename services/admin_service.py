"""Authorized lead management and dashboard operations."""

import sqlite3

from database import db
from services import automation_service, lead_service
from services.auth_service import admin_auth
from services.scoring_service import PRIORITIES


def count_leads(token: str, *, db_path: db.DatabasePath = None) -> int:
    """Return the total number of leads."""
    admin_auth.require_session(token)
    return lead_service.count_leads(db_path=db_path)


def list_leads(
    token: str, *, search: str = "", status: str | None = None,
    limit: int = 20, offset: int = 0, db_path: db.DatabasePath = None,
    course_id: int | None = None, priority: str | None = None,
) -> list[dict]:
    """List, search, or filter leads with bounded pagination."""
    admin_auth.require_session(token)
    if not isinstance(search, str) or len(search) > 254 or "\x00" in search:
        raise ValueError("Search must be text with at most 254 characters.")
    if status is not None and status not in db.LEAD_STATUSES:
        raise ValueError("Choose New, Contacted, or Closed.")
    if priority not in (None, *PRIORITIES):
        raise ValueError("Choose a listed lead priority.")
    if course_id is not None and (
        type(course_id) is not int or not 1 <= course_id <= 2**63 - 1
    ):
        raise ValueError("Choose a valid course.")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Page size must be between 1 and 100.")
    if type(offset) is not int or not 0 <= offset <= 2**63 - 1:
        raise ValueError("Offset must be a non-negative SQLite integer.")
    try:
        db.initialize(db_path)
        return db.search_leads(
            search.strip(), status, limit, offset, db_path,
            course_id=course_id, priority=priority,
        )
    except (sqlite3.Error, OSError):
        raise lead_service.LeadError(lead_service.STORAGE_ERROR) from None


def get_lead(token: str, lead_id: int, *, db_path: db.DatabasePath = None) -> dict | None:
    """Return a lead by ID."""
    admin_auth.require_session(token)
    return lead_service.get_lead(lead_id, db_path=db_path)


def update_lead_status(
    token: str, lead_id: int, status: str, *, db_path: db.DatabasePath = None,
) -> bool:
    """Commit a status change and its event together."""
    admin_auth.require_session(token)
    if type(lead_id) is not int or not 1 <= lead_id <= 2**63 - 1:
        raise ValueError("Lead ID must be a positive SQLite integer.")
    if status not in db.LEAD_STATUSES:
        raise ValueError("Choose New, Contacted, or Closed.")
    try:
        db.initialize(db_path)
        with db.connection(db_path, write=True) as conn:
            previous = db.update_status(conn, lead_id, status)
            if previous is None:
                raise lead_service.LeadError("Lead not found.")
            if previous == status:
                return False
            automation_service.record_status_change(conn, lead_id, previous, status)
    except (sqlite3.Error, OSError):
        raise lead_service.LeadError(lead_service.STORAGE_ERROR) from None
    return True


def list_activities(
    token: str, *, limit: int = 20, offset: int = 0,
    db_path: db.DatabasePath = None, lead_id: int | None = None,
) -> list[dict]:
    """Return a page of recorded activity."""
    admin_auth.require_session(token)
    return automation_service.list_activities(
        limit=limit, offset=offset, db_path=db_path, lead_id=lead_id
    )


def dashboard_statistics(
    token: str, *, db_path: db.DatabasePath = None, include_catalogue: bool = False,
) -> dict:
    """Return totals and groups by status, interest, and UTC day."""
    admin_auth.require_session(token)
    try:
        db.initialize(db_path)
        return db.dashboard_statistics(db_path, include_catalogue=include_catalogue)
    except (sqlite3.Error, OSError):
        raise lead_service.LeadError(lead_service.STORAGE_ERROR) from None
