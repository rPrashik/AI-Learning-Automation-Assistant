"""SQLite storage for consented enquiries."""

import os
import sqlite3
import threading
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Iterator

from database.remote_adapter import RemoteConnection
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
_INITIALIZATION_LOCK = threading.RLock()
_INITIALIZED_DATABASES: dict[tuple, int | None] = {}
_INITIALIZED_DATABASE_REVISIONS: dict[tuple, tuple] = {}


def _turso_credentials() -> tuple[str, str] | None:
    """Return configured Turso credentials or raise on partial configuration."""
    url = os.getenv("TURSO_DATABASE_URL", "").strip()
    token = os.getenv("TURSO_AUTH_TOKEN", "").strip()
    if bool(url) != bool(token):
        raise sqlite3.OperationalError(
            "Turso configuration requires both TURSO_DATABASE_URL and TURSO_AUTH_TOKEN."
        )
    return (url, token) if url else None


def uses_turso() -> bool:
    """Whether database operations are configured for the remote Turso database."""
    return _turso_credentials() is not None


def database_identity(path: DatabasePath = None) -> tuple:
    """Return a non-secret identity that changes when a SQLite file is replaced."""
    credentials = _turso_credentials()
    if credentials:
        return ("turso", credentials[0])

    target = Path(path if path is not None else (
        os.getenv("LEADS_DB_PATH") or DEFAULT_PATH
    )).expanduser().resolve()
    try:
        details = target.stat()
    except FileNotFoundError:
        return ("sqlite", str(target), None)
    replacement_marker = getattr(details, "st_birthtime_ns", None)
    if replacement_marker is None and os.name == "nt":
        replacement_marker = details.st_ctime_ns
    return (
        "sqlite", str(target), details.st_dev, details.st_ino, replacement_marker,
    )


def catalogue_cache_identity(path: DatabasePath = None) -> tuple:
    """Return a database-scoped catalogue key with a local-write revision marker."""
    identity = database_identity(path)
    if identity[0] == "turso":
        return identity, None

    target = Path(identity[1])
    revision = []
    for sidecar in (target, target.with_name(target.name + "-wal")):
        try:
            details = sidecar.stat()
            revision.append((details.st_size, details.st_mtime_ns))
        except FileNotFoundError:
            revision.append(None)
    return identity, tuple(revision)


def _sqlite_file_revision(path: DatabasePath = None) -> tuple:
    """Read local database and WAL metadata without opening a connection."""
    identity = database_identity(path)
    target = Path(identity[1])
    revision = []
    for file_path in (target, target.with_name(target.name + "-wal")):
        try:
            details = file_path.stat()
            revision.append((details.st_size, details.st_mtime_ns))
        except FileNotFoundError:
            revision.append(None)
    return tuple(revision)


def _raise_remote_error(error: Exception) -> None:
    """Translate remote-driver errors into the sqlite3 errors used by services."""
    import libsql

    detail = str(error).upper()
    is_constraint = isinstance(error, libsql.IntegrityError) or any(
        marker in detail for marker in ("SQLITE_CONSTRAINT", "CONSTRAINT FAILED")
    )
    if is_constraint:
        raise sqlite3.IntegrityError("Turso rejected a database constraint.") from None
    raise sqlite3.OperationalError("Turso database operation failed.") from None


@contextmanager
def connection(
    path: DatabasePath = None, *, write: bool = False
) -> Iterator[sqlite3.Connection | RemoteConnection]:
    """Open the configured database and commit or roll back before closing."""
    credentials = _turso_credentials()
    if credentials:
        try:
            import libsql
        except ImportError:
            raise sqlite3.OperationalError(
                "Turso is configured but the database driver is not installed."
            ) from None

        try:
            conn = libsql.connect(
                database=credentials[0], auth_token=credentials[1]
            )
        except libsql.Error as error:
            _raise_remote_error(error)
        except OSError:
            raise sqlite3.OperationalError("Turso database is unavailable.") from None
        except (TypeError, ValueError):
            raise sqlite3.OperationalError("Turso configuration is invalid.") from None
        try:
            remote_conn = RemoteConnection(conn)
            remote_conn.row_factory = sqlite3.Row
            with closing(remote_conn), remote_conn:
                if write:
                    remote_conn.execute("PRAGMA foreign_keys = ON")
                    remote_conn.execute("BEGIN IMMEDIATE")
                yield remote_conn
        except libsql.Error as error:
            _raise_remote_error(error)
        except OSError:
            raise sqlite3.OperationalError("Turso database is unavailable.") from None
        return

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
    """Initialize each database once per process, retrying if initialization fails."""
    with _INITIALIZATION_LOCK:
        identity = database_identity(path)
        if identity[0] == "turso":
            if identity in _INITIALIZED_DATABASES:
                return
            if _remote_schema_initialized(path):
                # This index is created last inside the schema transaction. Its
                # presence means migrations and course seeding committed earlier.
                _INITIALIZED_DATABASES[identity] = None
                return
        else:
            revision = _sqlite_file_revision(path)
            if identity in _INITIALIZED_DATABASES:
                if _INITIALIZED_DATABASE_REVISIONS.get(identity) == revision:
                    return
                # A file change may be an ordinary data write or a schema change.
                # Check SQLite's schema counter only after the cheap metadata check.
                current_version = _sqlite_schema_version(path)
                if _INITIALIZED_DATABASES[identity] == current_version:
                    _INITIALIZED_DATABASE_REVISIONS[identity] = _sqlite_file_revision(path)
                    return
        initialized_version = _initialize_schema(path)
        # The schema helper returns only after its connection context committed.
        initialized_identity = database_identity(path)
        if initialized_identity[0] == "sqlite":
            version = (
                initialized_version if initialized_version is not None
                else _sqlite_schema_version(path)
            )
            _INITIALIZED_DATABASES[initialized_identity] = version
            _INITIALIZED_DATABASE_REVISIONS[initialized_identity] = _sqlite_file_revision(path)
        else:
            _INITIALIZED_DATABASES[initialized_identity] = None


def _remote_schema_initialized(path: DatabasePath = None) -> bool:
    """Check the transactional schema-completion marker with one remote query."""
    with connection(path) as conn:
        return conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?",
            ("activity_email_event_support",),
        ).fetchone() is not None


def _sqlite_schema_version(path: DatabasePath = None) -> int:
    """Read SQLite's local schema counter without running schema initialization."""
    with connection(path) as conn:
        return int(conn.execute("PRAGMA schema_version").fetchone()[0])


def _initialize_schema(path: DatabasePath = None) -> int | None:
    """Create or migrate the schema without changing existing rows."""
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
                AND name = 'activity_email_event_support'
        """).fetchone()
        if legacy_activity:
            conn.execute("ALTER TABLE activity_logs RENAME TO activity_logs_legacy")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER NOT NULL REFERENCES leads(id),
                event_type TEXT NOT NULL
                    CHECK (event_type IN (
                        'LEAD_CREATED', 'LEAD_SCORED', 'LEAD_STATUS_UPDATED',
                        'ENQUIRY_CONFIRMATION_EMAIL_SENT',
                        'ENQUIRY_CONFIRMATION_EMAIL_FAILED'
                    )),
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
        conn.execute("""
            CREATE INDEX IF NOT EXISTS activity_email_event_support
            ON activity_logs (event_type)
        """)
        schema_version = (
            None if _turso_credentials()
            else int(conn.execute("PRAGMA schema_version").fetchone()[0])
        )
    return schema_version


def active_courses(path: DatabasePath = None) -> list[dict]:
    """Return the complete active catalogue in stable order without initializing it."""
    with connection(path) as conn:
        rows = conn.execute("""
            SELECT * FROM courses WHERE is_active = 1 ORDER BY title, id
        """)
        return [dict(row) for row in rows]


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


def get_enquiry_confirmation_data(
    lead_id: int, path: DatabasePath = None
) -> dict | None:
    """Read only the committed fields required by the customer confirmation."""
    with connection(path) as conn:
        row = conn.execute("""
            SELECT leads.id, leads.full_name, leads.email, leads.experience_level,
                   leads.preferred_timeline, courses.title AS course_title
            FROM leads LEFT JOIN courses ON courses.id = leads.course_id
            WHERE leads.id = ?
        """, (lead_id,)).fetchone()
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
        remote = uses_turso()
        if not remote:
            conn.create_function("casefold", 1, str.casefold, deterministic=True)
        limit_clause = "" if remote else "LIMIT :limit OFFSET :offset"
        search_clause = (
            "AND (:search = '' OR 1 = 1)" if remote else
            "AND (:search = '' OR instr(casefold(leads.full_name), :search) > 0 "
            "OR instr(casefold(leads.email), :search) > 0 "
            "OR instr(casefold(leads.area_of_interest), :search) > 0)"
        )
        parameters = {
            "status": status, "search": search.casefold(),
            "course": course_id, "priority": priority,
        }
        if not remote:
            parameters.update({"limit": limit, "offset": offset})
        rows = conn.execute("""
            SELECT leads.*, courses.title AS course_title
            FROM leads LEFT JOIN courses ON courses.id = leads.course_id
            WHERE (:status IS NULL OR leads.status = :status)
              AND (:course IS NULL OR leads.course_id = :course)
              AND (:priority IS NULL OR leads.lead_priority = :priority)
        """ + search_clause + " ORDER BY leads.id DESC " + limit_clause, parameters)
        results = [dict(row) for row in rows]
        if remote:
            if search:
                needle = search.casefold()
                results = [row for row in results if any(
                    needle in str(row.get(field) or "").casefold()
                    for field in ("full_name", "email", "area_of_interest")
                )]
            return results[offset:offset + limit]
        return results


def query_courses(
    search: str, category: str | None, difficulty: str | None,
    max_price: int | None, max_hours: int | None, sort: str,
    path: DatabasePath = None,
) -> list[dict]:
    """Look up active catalogue records using bound filter values."""
    with connection(path) as conn:
        remote = uses_turso()
        if not remote:
            conn.create_function("casefold", 1, str.casefold, deterministic=True)
        search_clause = (
            "AND (:search = '' OR 1 = 1)" if remote else
            "AND (:search = '' OR instr(casefold(title), :search) > 0 "
            "OR instr(casefold(skills), :search) > 0)"
        )
        rows = conn.execute("""
            SELECT * FROM courses WHERE is_active = 1
              AND (:category IS NULL OR category = :category)
              AND (:level IS NULL OR difficulty = :level)
              AND (:price IS NULL OR price <= :price)
              AND (:hours IS NULL OR duration_hours <= :hours)
        """ + search_clause + """
            ORDER BY CASE WHEN :sort = 'price' THEN price END,
                     CASE WHEN :sort = 'duration' THEN duration_hours END, title, id
        """, {
            "category": category, "level": difficulty, "price": max_price,
            "hours": max_hours, "search": search.casefold(), "sort": sort,
        })
        results = [dict(row) for row in rows]
        if remote and search:
            needle = search.casefold()
            results = [row for row in results if any(
                needle in str(row.get(field) or "").casefold()
                for field in ("title", "skills")
            )]
        return results[:100]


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
