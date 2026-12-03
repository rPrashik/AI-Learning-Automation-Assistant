import sqlite3

import pytest

import admin_cli
from database import db
from services import admin_service as admin
from services import auth_service as auth
from services import lead_service as leads


@pytest.fixture
def credentials(monkeypatch):
    password = "synthetic admin password"
    digest, salt = auth.create_password_hash(password)
    monkeypatch.setenv("ADMIN_USERNAME", "demo")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", digest)
    monkeypatch.setenv("ADMIN_PASSWORD_SALT", salt)
    monkeypatch.setenv("ADMIN_LOCKOUT_SECONDS", "300")
    monkeypatch.setenv("ADMIN_SESSION_SECONDS", "1800")
    verifier = auth.AdminAuth()
    monkeypatch.setattr(admin, "admin_auth", verifier)
    monkeypatch.setattr(admin_cli, "admin_auth", verifier)
    return verifier, password


@pytest.fixture
def session(credentials):
    verifier, password = credentials
    return verifier.login("demo", password)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "business_assistant.db"


def seed(path):
    return [
        leads.submit_lead("Jos\u00e9 Demo", "first@example.com", "Sales_100%",
                          consent=True, db_path=path),
        leads.submit_lead("Second Demo", "second@example.com", "Marketing",
                          consent=True, db_path=path),
    ]


def test_all_operations_require_authorization(path):
    for action, args in (
        (admin.count_leads, ()), (admin.list_leads, ()), (admin.get_lead, (1,)),
        (admin.update_lead_status, (1, "Closed")), (admin.list_activities, ()),
        (admin.dashboard_statistics, ()),
    ):
        with pytest.raises(auth.AuthError):
            action(True, *args, db_path=path)
    assert not path.exists()


def test_listing_search_pagination_and_filter(session, path):
    first, second = seed(path)
    admin.update_lead_status(session, second, "Contacted", db_path=path)
    for query in ("JOS\u00c9", "FIRST@", "_100%"):
        assert [row["id"] for row in admin.list_leads(
            session, search=query, db_path=path
        )] == [first]
    assert admin.list_leads(session, search="' OR 1=1 --", db_path=path) == []
    assert admin.list_leads(session, search="__", db_path=path) == []
    assert admin.list_leads(session, limit=1, offset=1, db_path=path)[0]["id"] == first
    assert admin.list_leads(session, status="Contacted", db_path=path)[0]["id"] == second
    assert admin.get_lead(session, first, db_path=path)["email"] == "first@example.com"
    assert admin.count_leads(session, db_path=path) == 2


def test_status_errors_no_op_and_multiple_events(session, path):
    first, second = seed(path)
    with pytest.raises(ValueError):
        admin.update_lead_status(session, first, "Invalid", db_path=path)
    with pytest.raises(leads.LeadError, match="Lead not found"):
        admin.update_lead_status(session, second + 10, "Closed", db_path=path)
    assert not admin.update_lead_status(session, first, "New", db_path=path)
    assert admin.update_lead_status(session, first, "Contacted", db_path=path)
    assert admin.update_lead_status(session, first, "Closed", db_path=path)
    events = admin.list_activities(session, db_path=path)
    assert [event["description"] for event in events[:2]] == [
        "Lead status changed from Contacted to Closed.",
        "Lead status changed from New to Contacted.",
    ]
    assert all(event["event_type"] == "LEAD_STATUS_UPDATED" for event in events[:2])
    assert len(events) == 6


def test_status_update_rolls_back_on_failed_event(session, path):
    first, _ = seed(path)
    with db.connection(path, write=True) as conn:
        conn.execute("""
            CREATE TRIGGER fail_event AFTER INSERT ON activity_logs
            WHEN NEW.event_type = 'LEAD_STATUS_UPDATED'
            BEGIN SELECT RAISE(FAIL, 'private'); END
        """)
    with pytest.raises(leads.LeadError, match="Lead storage is unavailable"):
        admin.update_lead_status(session, first, "Closed", db_path=path)
    assert admin.get_lead(session, first, db_path=path)["status"] == "New"
    assert len(admin.list_activities(session, db_path=path)) == 4


def test_statistics_empty_and_populated(session, path):
    empty = admin.dashboard_statistics(session, db_path=path)
    assert empty == {
        "total_leads": 0, "total_activities": 0,
        "by_status": {"New": 0, "Contacted": 0, "Closed": 0},
        "by_interest": {}, "by_date": {},
    }
    first, _ = seed(path)
    admin.update_lead_status(session, first, "Contacted", db_path=path)
    stats = admin.dashboard_statistics(session, db_path=path)
    assert stats["by_status"] == {"New": 1, "Contacted": 1, "Closed": 0}
    assert stats["by_interest"] == {"Marketing": 1, "Sales_100%": 1}
    assert stats["total_leads"] == sum(stats["by_date"].values()) == 2
    assert stats["total_activities"] == 5


def test_phase_three_migration_preserves_events_and_unique_creation(session, path):
    first, _ = seed(path)
    with db.connection(path, write=True) as conn:
        conn.execute("ALTER TABLE activity_logs RENAME TO copy")
        conn.execute("""
            CREATE TABLE activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER NOT NULL REFERENCES leads(id),
                event_type TEXT NOT NULL CHECK(event_type = 'LEAD_CREATED'),
                description TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE (lead_id, event_type)
            )
        """)
        conn.execute("INSERT INTO activity_logs SELECT * FROM copy WHERE event_type = 'LEAD_CREATED'")
        conn.execute("DROP TABLE copy")
    old_events = admin.list_activities(session, db_path=path)
    assert [event["id"] for event in old_events] == [3, 1]
    assert admin.update_lead_status(session, first, "Closed", db_path=path)
    assert admin.list_activities(session, db_path=path)[1:] == old_events
    with pytest.raises(sqlite3.IntegrityError), db.connection(path, write=True) as conn:
        db.insert_activity(conn, first, "LEAD_CREATED", "Lead created.",
                           old_events[0]["created_at"])


def test_cli_shows_only_generic_failure_before_login(credentials, monkeypatch, capsys):
    monkeypatch.setattr(admin_cli, "load_config", lambda: None)
    monkeypatch.setattr(admin_cli, "getpass", lambda _: "wrong")
    monkeypatch.setattr("builtins.input", lambda _: "demo")
    admin_cli.main()
    assert capsys.readouterr().out == auth.INVALID_LOGIN + "\n"
