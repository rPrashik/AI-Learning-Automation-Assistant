"""Public operations over the demonstration course catalogue."""

import re
import sqlite3

from database import db
from database.seed_courses import CATEGORIES, DIFFICULTIES


class CourseError(Exception):
    """A catalogue error safe to display in the interface."""


def list_courses(
    *, search: str = "", category: str | None = None, difficulty: str | None = None,
    max_price: int | None = None, max_hours: int | None = None,
    sort: str = "title", db_path: db.DatabasePath = None,
) -> list[dict]:
    """Search by title or skill and apply catalogue filters."""
    if not isinstance(search, str) or len(search) > 150:
        raise ValueError("Course search must be at most 150 characters.")
    if category not in (None, *CATEGORIES) or difficulty not in (None, *DIFFICULTIES):
        raise ValueError("Choose a listed category or difficulty.")
    if sort not in ("title", "price", "duration") or any(
        value is not None and (type(value) is not int or not 0 <= value <= 1_000_000)
        for value in (max_price, max_hours)
    ):
        raise ValueError("Choose valid course filters.")
    try:
        db.initialize(db_path)
        return db.query_courses(
            search.strip(), category, difficulty, max_price, max_hours, sort, db_path
        )
    except (sqlite3.Error, OSError):
        raise CourseError("The course catalogue is temporarily unavailable.") from None


def get_course(course_id: int, *, db_path: db.DatabasePath = None) -> dict | None:
    """Resolve a valid active course ID."""
    if type(course_id) is not int or not 1 <= course_id <= 2**63 - 1:
        raise ValueError("Choose a valid course.")
    try:
        db.initialize(db_path)
        with db.connection(db_path) as conn:
            return db.active_course(conn, course_id)
    except (sqlite3.Error, OSError):
        raise CourseError("The course catalogue is temporarily unavailable.") from None


def compare_courses(ids: list[int], *, db_path: db.DatabasePath = None) -> list[dict]:
    """Return up to three distinct records in selection order."""
    if len(ids) > 3 or any(type(value) is not int for value in ids):
        raise ValueError("Choose up to three courses to compare.")
    records = {course["id"]: course for course in list_courses(db_path=db_path)}
    if any(course_id not in records for course_id in ids):
        raise ValueError("A selected course is no longer available.")
    return [records[course_id] for course_id in dict.fromkeys(ids)]


def relevant_courses(text: str, courses: list[dict], *, limit: int = 6) -> list[dict]:
    """Rank SQLite results by keyword overlap with titles and skills."""
    ignored = {"and", "the", "for", "with", "what", "course", "courses",
               "learning", "learn", "beginner", "recommend", "recommendations"}
    def terms(value: str) -> set[str]:
        return set(re.findall(r"\w{2,}", value.casefold())) - ignored

    query = terms(text)
    ranked = []
    for course in courses:
        score = (
            3 * len(query & terms(course["title"]))
            + 2 * len(query & terms(course["skills"]))
            + len(query & terms(course["category"]))
        )
        if score:
            ranked.append((score, course))
    ranked.sort(key=lambda item: (-item[0], item[1]["title"]))
    return [course for _, course in ranked[:limit]]
