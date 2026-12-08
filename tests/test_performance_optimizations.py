"""Initialization and public catalogue cache regression coverage."""

from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor

import pytest

from database import db
from services import course_service
from services.course_service import list_courses


def test_warm_initialization_skips_schema_sql_and_database_connection(tmp_path, monkeypatch):
    path = tmp_path / "warm.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    schema_calls = []
    original = db._initialize_schema

    def counted(target):
        schema_calls.append(target)
        return original(target)

    monkeypatch.setattr(db, "_initialize_schema", counted)
    db.initialize(path)
    connection_calls = []
    original_connection = db.connection

    def counted_connection(*args, **kwargs):
        connection_calls.append((args, kwargs))
        return original_connection(*args, **kwargs)

    monkeypatch.setattr(db, "connection", counted_connection)
    db.initialize(path)

    assert schema_calls == [path]
    assert connection_calls == []
    monkeypatch.setattr(db, "connection", original_connection)
    with db.connection(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 18


def test_concurrent_initialization_runs_schema_once(tmp_path, monkeypatch):
    path = tmp_path / "concurrent.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    schema_calls = []
    original = db._initialize_schema

    def counted(target):
        schema_calls.append(target)
        return original(target)

    monkeypatch.setattr(db, "_initialize_schema", counted)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _index: db.initialize(path), range(16)))

    assert schema_calls == [path]
    with db.connection(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 18


def test_initialization_failure_is_not_cached_and_can_retry(tmp_path, monkeypatch):
    path = tmp_path / "retry.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    calls = []
    original = db._initialize_schema

    def fail_once(target):
        calls.append(target)
        if len(calls) == 1:
            raise OSError("synthetic initialization failure")
        return original(target)

    monkeypatch.setattr(db, "_initialize_schema", fail_once)
    with pytest.raises(OSError, match="synthetic initialization failure"):
        db.initialize(path)
    db.initialize(path)

    assert calls == [path, path]
    with db.connection(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 18


def test_recreated_sqlite_path_is_initialized_again(tmp_path, monkeypatch):
    path = tmp_path / "recreated.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    schema_calls = []
    original = db._initialize_schema

    def counted(target):
        schema_calls.append(target)
        return original(target)

    monkeypatch.setattr(db, "_initialize_schema", counted)
    db.initialize(path)
    path.unlink()
    db.initialize(path)
    db.initialize(path)

    assert len(schema_calls) == 2
    with db.connection(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 18


@pytest.mark.parametrize("marker_exists", [True, False])
def test_remote_schema_marker_skips_or_runs_initialization(monkeypatch, marker_exists):
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://synthetic.example")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "synthetic-token")
    monkeypatch.setattr(db, "_INITIALIZED_DATABASES", {})
    connections = []
    schema_calls = []

    class Cursor:
        def fetchone(self):
            return (1,) if marker_exists else None

    class Connection:
        def execute(self, _sql, _parameters=()):
            return Cursor()

    @contextmanager
    def fake_connection(_path=None, *, write=False):
        connections.append(write)
        yield Connection()

    monkeypatch.setattr(db, "connection", fake_connection)
    monkeypatch.setattr(
        db, "_initialize_schema", lambda path=None: schema_calls.append(path)
    )

    db.initialize()
    db.initialize()

    assert connections == [False]
    assert schema_calls == ([] if marker_exists else [None])


def test_remote_read_connection_skips_foreign_key_setup_but_writes_keep_it(
    monkeypatch,
):
    import libsql

    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://synthetic.example")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "synthetic-token")
    statements = []

    class FakeConnection:
        def execute(self, statement, _parameters=()):
            statements.append(statement)
            return None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def close(self):
            return None

    monkeypatch.setattr(libsql, "connect", lambda **_kwargs: FakeConnection())
    with db.connection():
        pass
    assert statements == []

    with db.connection(write=True):
        pass
    assert statements == ["PRAGMA foreign_keys = ON", "BEGIN IMMEDIATE"]


def test_course_catalogue_is_cached_by_database_and_filters_from_cached_rows(
    tmp_path, monkeypatch,
):
    first = tmp_path / "first.db"
    second = tmp_path / "second.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    db.initialize(first)
    db.initialize(second)
    course_service.clear_course_cache()
    fetches = []
    original = db.active_courses

    def counted(path=None):
        fetches.append(path)
        return original(path)

    monkeypatch.setattr(db, "active_courses", counted)
    all_courses = list_courses(db_path=first)
    [python_course] = list_courses(search="pandas", db_path=first)
    [cheapest] = list_courses(max_price=700, sort="price", db_path=first)
    second_catalogue = list_courses(db_path=second)

    assert len(all_courses) == len(second_catalogue) == 18
    assert python_course["title"] == "Python for Data Science"
    assert cheapest["title"] == "Business Fundamentals"
    assert fetches == [first, second]


def test_course_cache_expires_and_clear_invalidates(tmp_path, monkeypatch):
    path = tmp_path / "expiry.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    db.initialize(path)
    course_service.clear_course_cache()
    current_time = [100.0]
    monkeypatch.setattr(course_service, "monotonic", lambda: current_time[0])
    fetches = []
    original = db.active_courses

    def counted(target=None):
        fetches.append(target)
        return original(target)

    monkeypatch.setattr(db, "active_courses", counted)
    assert len(list_courses(db_path=path)) == 18
    assert len(list_courses(db_path=path)) == 18
    current_time[0] += course_service.COURSE_CACHE_TTL_SECONDS + 1
    assert len(list_courses(db_path=path)) == 18
    course_service.clear_course_cache(path)
    assert len(list_courses(db_path=path)) == 18

    assert fetches == [path, path, path]


def test_local_course_change_invalidates_cached_catalogue_revision(tmp_path, monkeypatch):
    path = tmp_path / "write-invalidation.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    course_service.clear_course_cache()
    assert len(list_courses(db_path=path)) == 18
    with db.connection(path, write=True) as conn:
        conn.execute("UPDATE courses SET is_active = 0 WHERE title = ?", ("Python Programming",))

    assert len(list_courses(db_path=path)) == 17
