import sqlite3

import pytest

from database import db


def test_partial_turso_configuration_is_an_error_without_sqlite_fallback(
    tmp_path, monkeypatch
):
    database = tmp_path / "must-not-be-created.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", "https://example.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")

    with pytest.raises(sqlite3.OperationalError, match="requires both"):
        with db.connection(database):
            pass

    assert not database.exists()


def test_remote_connection_failure_is_safe_and_does_not_fall_back(tmp_path, monkeypatch):
    import libsql

    monkeypatch.setenv("TURSO_DATABASE_URL", "https://example.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "synthetic-token")
    local_path = tmp_path / "must-not-fallback.db"
    monkeypatch.setenv("LEADS_DB_PATH", str(local_path))

    def fail_connect(*args, **kwargs):
        raise libsql.OperationalError("private connection detail")

    monkeypatch.setattr(libsql, "connect", fail_connect)
    with pytest.raises(sqlite3.OperationalError) as error:
        with db.connection():
            pass

    assert str(error.value) == "Turso database operation failed."
    assert not local_path.exists()


def test_local_sqlite_still_initializes_and_seeds(tmp_path, monkeypatch):
    database = tmp_path / "local.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")

    db.initialize(database)
    db.initialize(database)

    with db.connection(database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 18
        assert conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 0


def test_turso_remote_schema_lead_scoring_activity_and_rollback(monkeypatch):
    from uuid import uuid4

    from database.seed_courses import COURSES
    from services import lead_service
    from services.automation_service import list_activities
    from services.course_service import list_courses
    from services.lead_service import LeadError, get_lead, submit_lead

    url, token = _local_turso_credentials()
    monkeypatch.setenv("TURSO_DATABASE_URL", url)
    monkeypatch.setenv("TURSO_AUTH_TOKEN", token)

    with db.connection() as conn:
        assert conn.execute("SELECT 1").fetchone()[0] == 1

    db.initialize()
    db.initialize()
    courses = list_courses()
    expected_titles = {course[0] for course in COURSES}
    assert expected_titles.issubset({course["title"] for course in courses})
    assert any(course["title"] == "Python Programming" for course in
               list_courses(search="PYTHON PROGRAMMING"))

    tag = uuid4().hex
    email = f"turso-test-{tag}@example.invalid"
    assert not db.search_leads(email, None, 10, 0)
    course_id = courses[0]["id"]
    lead_id = None
    try:
        lead_id = submit_lead(
            "Synthetic Turso Verification", email, "Software Development",
            consent=True, course_id=course_id, enrollment_intent="Ready to enroll",
            preferred_timeline="Within one week",
        )
        with pytest.raises(LeadError, match="already submitted recently"):
            submit_lead(
                "Synthetic Turso Verification", email, "Software Development",
                consent=True, course_id=course_id,
                enrollment_intent="Ready to enroll",
                preferred_timeline="Within one week",
            )
        lead = get_lead(lead_id)
        assert lead and lead["email"] == email and lead["id"] == lead_id
        assert lead["lead_score"] == 100 and lead["lead_priority"] == "High"
        matches = db.search_leads(email.upper(), None, 10, 0)
        assert [row["id"] for row in matches] == [lead_id]
        activities = list_activities(lead_id=lead_id)
        assert {event["event_type"] for event in activities} == {
            "LEAD_CREATED", "LEAD_SCORED",
        }
        assert any("100/100 (High priority)" in event["description"] for event in activities)
        statistics = db.dashboard_statistics(include_catalogue=True)
        assert statistics["total_leads"] >= 1
        assert statistics["total_activities"] >= 2
        assert statistics["by_priority"]["High"] >= 1
        assert len(db.search_leads("", None, 1, 0)) <= 1

        db.initialize()
        assert get_lead(lead_id)["email"] == email

        failed_email = f"turso-rollback-{tag}@example.invalid"
        activities_before_rollback = db.count_activities()

        def fail_scoring(*args, **kwargs):
            raise sqlite3.IntegrityError("synthetic transaction failure")

        monkeypatch.setattr(lead_service, "record_lead_score", fail_scoring)
        with pytest.raises(LeadError):
            submit_lead(
                "Synthetic Rollback Verification", failed_email,
                "Software Development", consent=True,
                duplicate_window_seconds=0,
            )
        assert not db.search_leads(failed_email, None, 10, 0)
        assert db.count_activities() == activities_before_rollback
    finally:
        if lead_id is not None:
            with db.connection(write=True) as conn:
                conn.execute("DELETE FROM activity_logs WHERE lead_id = ?", (lead_id,))
                conn.execute("DELETE FROM leads WHERE id = ?", (lead_id,))


def _local_turso_credentials() -> tuple[str, str]:
    import os
    from pathlib import Path

    from dotenv import dotenv_values

    values = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    url = os.getenv("TURSO_DATABASE_URL") or values.get("TURSO_DATABASE_URL") or ""
    token = os.getenv("TURSO_AUTH_TOKEN") or values.get("TURSO_AUTH_TOKEN") or ""
    if not url or not token:
        pytest.skip("Private local Turso credentials are not configured.")
    return url, token
