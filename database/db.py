"""SQLite storage for consented enquiries."""

import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Iterator

from database.seed_courses import seed_courses

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "data" / "business_assistant.db"
DatabasePath = str | Path | None
LEAD_STATUSES = ("New", "Contacted", "Closed")
LEAD_COLUMNS = (
    ("course_id", "INTEGER REFERENCES courses(id)"),
    ("experience_level", "TEXT"),
    ("enrollment_intent", "TEXT"),
    ("preferred_timeline", "TEXT"),
    ("lead_score", "INTEGER CHECK (lead_score BETWEEN 0 AND 100)"),
    ("lead_priority", "TEXT CHECK (lead_priority IN ('High', 'Medium', 'Low'))"),
)


@contextmanager
def connection(
    path: DatabasePath = None, *, write: bool = False
) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection and commit or roll back before closing."""
    target = Path(path if path is not None else (
        os.getenv("LEADS_DB_PATH") or DEFAULT_PATH
    )).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(target, timeout=5)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn


def initialize(path: DatabasePath = None) -> None:
    """Create the schema without changing any existing rows."""
    with connection(path, write=True) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                difficulty TEXT NOT NULL
                    CHECK (difficulty IN ('Beginner', 'Intermediate', 'Advanced')),
                duration_hours INTEGER NOT NULL CHECK (duration_hours > 0),
                price INTEGER NOT NULL CHECK (price >= 0),
                prerequisites TEXT NOT NULL,
                learning_outcomes TEXT NOT NULL,
                syllabus TEXT NOT NULL,
                skills TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS courses_category
            ON courses (is_active, category, difficulty)
        """)
        seed_courses(conn)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL,
                phone TEXT,
                area_of_interest TEXT NOT NULL,
                enquiry TEXT,
                consent INTEGER NOT NULL CHECK (consent = 1),
                status TEXT NOT NULL DEFAULT 'New'
                    CHECK (status IN ('New', 'Contacted', 'Closed')),
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS leads_email_created
            ON leads (email, created_at)
        """)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(leads)")}
        for name, definition in LEAD_COLUMNS:
            if name not in columns:
                # Both identifiers and definitions come from the schema constants.
                conn.execute(f"ALTER TABLE leads ADD COLUMN {name} {definition}")
        conn.execute("CREATE INDEX IF NOT EXISTS leads_course ON leads (course_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS leads_priority ON leads (lead_priority)")
        legacy_activity = conn.execute("""
            SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'activity_logs'
        """).fetchone() and not conn.execute("""
            SELECT 1 FROM sqlite_master WHERE type = 'index'
                AND name = 'activity_one_score'
        """).fetchone()
        if legacy_activity:
            conn.execute("ALTER TABLE activity_logs RENAME TO activity_logs_legacy")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER NOT NULL REFERENCES leads(id),
                event_type TEXT NOT NULL
                    CHECK (event_type IN ('LEAD_CREATED', 'LEAD_SCORED', 'LEAD_STATUS_UPDATED')),
                description TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        if legacy_activity:
            conn.execute("""
                INSERT INTO activity_logs (id, lead_id, event_type, description, created_at)
                SELECT id, lead_id, event_type, description, created_at
                FROM activity_logs_legacy
            """)
            conn.execute("DROP TABLE activity_logs_legacy")
        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS activity_one_creation
            ON activity_logs (lead_id) WHERE event_type = 'LEAD_CREATED'
        """)
        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS activity_one_score
            ON activity_logs (lead_id) WHERE event_type = 'LEAD_SCORED'
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS activity_created
            ON activity_logs (created_at DESC, id DESC)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS activity_lead_created
            ON activity_logs (lead_id, created_at DESC, id DESC)
        """)


def insert_if_new(
    conn: sqlite3.Connection, details: dict[str, str | int | None], window_seconds: int
) -> int | None:
    """Check and insert under the caller's write transaction."""
    now = datetime.now(UTC)
    params = {
        **dict.fromkeys(name for name, _ in LEAD_COLUMNS),
        **details,
        "cutoff": (now - timedelta(seconds=window_seconds)).isoformat(),
        "created_at": now.isoformat(),
    }
    if window_seconds and conn.execute("""
        SELECT 1 FROM leads
        WHERE email = :email AND full_name = :full_name
            AND phone IS :phone AND area_of_interest = :area_of_interest
            AND enquiry IS :enquiry AND created_at >= :cutoff
            AND course_id IS :course_id
            AND experience_level IS :experience_level
            AND coalesce(enrollment_intent, 'Just exploring')
                IS coalesce(:enrollment_intent, 'Just exploring')
            AND coalesce(preferred_timeline, 'Not decided')
                IS coalesce(:preferred_timeline, 'Not decided')
        LIMIT 1
    """, params).fetchone():
        return None
    cursor = conn.execute("""
        INSERT INTO leads (
            full_name, email, phone, area_of_interest, enquiry, consent, created_at,
            course_id, experience_level, enrollment_intent, preferred_timeline,
            lead_score, lead_priority
        )
        VALUES (
            :full_name, :email, :phone, :area_of_interest, :enquiry, 1, :created_at,
            :course_id, :experience_level, :enrollment_intent, :preferred_timeline,
            :lead_score, :lead_priority
        )
    """, params)
    return cursor.lastrowid


def get_lead(lead_id: int, path: DatabasePath = None) -> dict | None:
    with connection(path) as conn:
        row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return dict(row) if row else None


def list_leads(limit: int, offset: int, path: DatabasePath = None) -> list[dict]:
    with connection(path) as conn:
        rows = conn.execute(
            "SELECT * FROM leads ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)
        )
        return [dict(row) for row in rows]


def count_leads(path: DatabasePath = None) -> int:
    with connection(path) as conn:
        return conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]


def insert_activity(
    conn: sqlite3.Connection,
    lead_id: int,
    event_type: str,
    description: str,
    created_at: str,
) -> None:
    """Insert an activity using the caller's connection."""
    conn.execute("""
        INSERT INTO activity_logs (lead_id, event_type, description, created_at)
        VALUES (?, ?, ?, ?)
    """, (lead_id, event_type, description, created_at))


def list_activities(
    limit: int, offset: int, path: DatabasePath = None, *, lead_id: int | None = None
) -> list[dict]:
    with connection(path) as conn:
        if lead_id is None:
            rows = conn.execute("""
                SELECT * FROM activity_logs ORDER BY created_at DESC, id DESC
                LIMIT ? OFFSET ?
            """, (limit, offset))
        else:
            rows = conn.execute("""
                SELECT * FROM activity_logs WHERE lead_id = ?
                ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?
            """, (lead_id, limit, offset))
        return [dict(row) for row in rows]


def count_activities(path: DatabasePath = None) -> int:
    with connection(path) as conn:
        return conn.execute("SELECT COUNT(*) FROM activity_logs").fetchone()[0]


def search_leads(
    search: str, status: str | None, limit: int, offset: int,
    path: DatabasePath = None, *, course_id: int | None = None,
    priority: str | None = None,
) -> list[dict]:
    """Find literal text matches within the requested status and page."""
    with connection(path) as conn:
        conn.create_function("casefold", 1, str.casefold, deterministic=True)
        rows = conn.execute("""
            SELECT leads.*, courses.title AS course_title
            FROM leads LEFT JOIN courses ON courses.id = leads.course_id
            WHERE (:status IS NULL OR leads.status = :status)
              AND (:course IS NULL OR leads.course_id = :course)
              AND (:priority IS NULL OR leads.lead_priority = :priority)
              AND (:search = '' OR instr(casefold(leads.full_name), :search) > 0
                OR instr(casefold(leads.email), :search) > 0
                OR instr(casefold(leads.area_of_interest), :search) > 0)
            ORDER BY leads.id DESC LIMIT :limit OFFSET :offset
        """, {"status": status, "search": search.casefold(),
              "limit": limit, "offset": offset, "course": course_id, "priority": priority})
        return [dict(row) for row in rows]


def query_courses(
    search: str, category: str | None, difficulty: str | None,
    max_price: int | None, max_hours: int | None, sort: str,
    path: DatabasePath = None,
) -> list[dict]:
    """Look up active catalogue records using bound filter values."""
    with connection(path) as conn:
        conn.create_function("casefold", 1, str.casefold, deterministic=True)
        rows = conn.execute("""
            SELECT * FROM courses WHERE is_active = 1
              AND (:category IS NULL OR category = :category)
              AND (:level IS NULL OR difficulty = :level)
              AND (:price IS NULL OR price <= :price)
              AND (:hours IS NULL OR duration_hours <= :hours)
              AND (:search = '' OR instr(casefold(title), :search) > 0
                OR instr(casefold(skills), :search) > 0)
            ORDER BY CASE WHEN :sort = 'price' THEN price END,
                     CASE WHEN :sort = 'duration' THEN duration_hours END, title, id
            LIMIT 100
        """, {
            "category": category, "level": difficulty, "price": max_price,
            "hours": max_hours, "search": search.casefold(), "sort": sort,
        })
        return [dict(row) for row in rows]


def active_course(conn: sqlite3.Connection, course_id: int) -> dict | None:
    """Read an active course on the given connection."""
    row = conn.execute(
        "SELECT * FROM courses WHERE id = ? AND is_active = 1", (course_id,)
    ).fetchone()
    return dict(row) if row else None


def update_status(
    conn: sqlite3.Connection, lead_id: int, status: str
) -> str | None:
    """Update the lead and return its prior status, or None if it is absent."""
    row = conn.execute("SELECT status FROM leads WHERE id = ?", (lead_id,)).fetchone()
    if row is None:
        return None
    previous = row["status"]
    if previous != status:
        conn.execute("UPDATE leads SET status = ? WHERE id = ?", (status, lead_id))
    return previous


def dashboard_statistics(path: DatabasePath = None, *, include_catalogue: bool = False) -> dict:
    """Read consistent dashboard totals and groups from one snapshot."""
    with connection(path) as conn:
        conn.execute("BEGIN")
        by_status = dict.fromkeys(LEAD_STATUSES, 0)
        by_status.update(dict(conn.execute(
            "SELECT status, COUNT(*) FROM leads GROUP BY status"
        ).fetchall()))
        by_interest = dict(conn.execute("""
            SELECT area_of_interest, COUNT(*) FROM leads
            GROUP BY area_of_interest ORDER BY area_of_interest
        """).fetchall())
        by_date = dict(conn.execute("""
            SELECT substr(created_at, 1, 10) AS day, COUNT(*) FROM leads
            GROUP BY day ORDER BY day
        """).fetchall())
        statistics = {
            "total_leads": sum(by_status.values()),
            "total_activities": conn.execute("SELECT COUNT(*) FROM activity_logs").fetchone()[0],
            "by_status": by_status,
            "by_interest": by_interest,
            "by_date": by_date,
        }
        if include_catalogue:
            by_priority = dict.fromkeys(("High", "Medium", "Low", "Unscored"), 0)
            by_priority.update(dict(conn.execute("""
                SELECT coalesce(lead_priority, 'Unscored'), COUNT(*)
                FROM leads GROUP BY lead_priority
            """).fetchall()))
            statistics.update({
                "active_courses": conn.execute(
                    "SELECT COUNT(*) FROM courses WHERE is_active = 1"
                ).fetchone()[0],
                "by_priority": by_priority,
                "by_course": dict(conn.execute("""
                    SELECT courses.title, COUNT(*) FROM leads
                    JOIN courses ON courses.id = leads.course_id
                    GROUP BY courses.id ORDER BY COUNT(*) DESC, courses.title
                """).fetchall()),
                "by_category": dict(conn.execute("""
                    SELECT courses.category, COUNT(*) FROM leads
                    JOIN courses ON courses.id = leads.course_id
                    GROUP BY courses.category ORDER BY courses.category
                """).fetchall()),
            })
        return statistics
