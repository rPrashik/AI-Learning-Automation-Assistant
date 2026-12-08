"""Public operations over the demonstration course catalogue."""

import re
import sqlite3
import threading
from collections import OrderedDict
from time import monotonic

from database import db
from database.seed_courses import CATEGORIES, DIFFICULTIES


class CourseError(Exception):
    """A catalogue error safe to display in the interface."""


COURSE_CACHE_TTL_SECONDS = 60
MAX_COURSE_CACHE_IDENTITIES = 16
_COURSE_CACHE: OrderedDict[tuple, tuple[float, tuple[dict, ...]]] = OrderedDict()
_COURSE_CACHE_LOCK = threading.RLock()


def clear_course_cache(db_path: db.DatabasePath = None) -> None:
    """Invalidate cached public catalogue data globally or for one database."""
    with _COURSE_CACHE_LOCK:
        if db_path is None:
            _COURSE_CACHE.clear()
            return
        identity = db.database_identity(db_path)
        for key in tuple(_COURSE_CACHE):
            if key[0] == identity:
                del _COURSE_CACHE[key]


def _catalogue(db_path: db.DatabasePath) -> list[dict]:
    """Read and cache only non-sensitive course rows for a bounded interval."""
    identity, revision = db.catalogue_cache_identity(db_path)
    key = (identity, revision)
    now = monotonic()
    with _COURSE_CACHE_LOCK:
        cached = _COURSE_CACHE.get(key)
        if cached is not None and now - cached[0] < COURSE_CACHE_TTL_SECONDS:
            _COURSE_CACHE.move_to_end(key)
            return [dict(course) for course in cached[1]]

        courses = tuple(db.active_courses(db_path))
        _COURSE_CACHE[key] = (monotonic(), courses)
        _COURSE_CACHE.move_to_end(key)
        # Remove expired entries first, then enforce a strict identity bound.
        expired = [
            cached_key for cached_key, (created, _) in _COURSE_CACHE.items()
            if monotonic() - created >= COURSE_CACHE_TTL_SECONDS
        ]
        for cached_key in expired:
            _COURSE_CACHE.pop(cached_key, None)
        while len(_COURSE_CACHE) > MAX_COURSE_CACHE_IDENTITIES:
            _COURSE_CACHE.popitem(last=False)
        return [dict(course) for course in courses]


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
        courses = _catalogue(db_path)
        needle = search.strip().casefold()
        matches = [course for course in courses if (
            (category is None or course["category"] == category)
            and (difficulty is None or course["difficulty"] == difficulty)
            and (max_price is None or course["price"] <= max_price)
            and (max_hours is None or course["duration_hours"] <= max_hours)
            and (not needle or needle in course["title"].casefold()
                 or needle in course["skills"].casefold())
        )]
        order = {
            "title": lambda course: (course["title"], course["id"]),
            "price": lambda course: (course["price"], course["title"], course["id"]),
            "duration": lambda course: (
                course["duration_hours"], course["title"], course["id"]
            ),
        }
        matches.sort(key=order[sort])
        return matches[:100]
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
