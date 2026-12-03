import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest

from database import db
from services import automation_service as activity
from services import lead_service as leads


@pytest.fixture
def path(tmp_path):
    return tmp_path / "business_assistant.db"


def submit(path, *, consent=True, email="demo@example.com", enquiry="Synthetic note"):
    return leads.submit_lead(
        "Ananya Demo", email, "Marketing", phone="+91 98765 43210",
        enquiry=enquiry, consent=consent, db_path=path,
    )


def test_initialization_preserves_historical_leads_without_backfill(path):
    db.initialize(path)
    with db.connection(path, write=True) as conn:
        old_id = db.insert_if_new(conn, {
            "full_name": "Historical Demo", "email": "old@example.com",
            "area_of_interest": "Marketing", "phone": None, "enquiry": None,
        }, 300)
        conn.execute("DROP TABLE activity_logs")
    db.initialize(path)
    db.initialize(path)
    assert leads.get_lead(old_id, db_path=path) is not None
    assert activity.count_activities(db_path=path) == 0


def test_submission_creates_one_persistent_utc_event_without_personal_data(path):
    lead_id = submit(path)
    db.initialize(path)
    scored, event = activity.list_activities(lead_id=lead_id, db_path=path)
    assert scored['event_type'] == 'LEAD_SCORED'
    assert event["lead_id"] == lead_id
    assert event["event_type"] == "LEAD_CREATED"
    assert event["description"] == "Lead created."
    assert datetime.fromisoformat(event["created_at"]).utcoffset() == timedelta(0)
    assert activity.count_activities(db_path=path) == 2


def test_duplicate_does_not_create_activity(path):
    submit(path)
    with pytest.raises(leads.LeadError, match="already submitted"):
        submit(path)
    assert activity.count_activities(db_path=path) == 2


@pytest.mark.parametrize("details", [{"consent": False}, {"email": "invalid"}])
def test_rejected_leads_create_no_activity(path, details):
    with pytest.raises(ValueError):
        submit(path, **details)
    assert not path.exists()
    assert activity.count_activities(db_path=path) == 0


def test_activity_failure_rolls_back_both_inserts(path):
    db.initialize(path)
    with db.connection(path, write=True) as conn:
        conn.execute("""
            CREATE TRIGGER fail_activity AFTER INSERT ON activity_logs
            BEGIN SELECT RAISE(FAIL, 'private trigger details'); END
        """)
    with pytest.raises(leads.LeadError) as error:
        submit(path)
    assert str(error.value) == leads.STORAGE_ERROR
    assert leads.count_leads(db_path=path) == 0
    assert activity.count_activities(db_path=path) == 0


def test_activity_pagination_count_and_lead_filter(path):
    ids = [submit(path, enquiry=str(index)) for index in range(4)]
    page = activity.list_activities(limit=2, offset=1, db_path=path)
    assert [event["lead_id"] for event in page] == [ids[3], ids[2]]
    assert activity.count_activities(db_path=path) == 8
    assert activity.list_activities(lead_id=ids[0] + 100, db_path=path) == []


def test_foreign_key_and_event_type_validation(path):
    db.initialize(path)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        with db.connection(path, write=True) as conn:
            activity.record_activity(conn, 999, activity.LEAD_CREATED)
    with pytest.raises(ValueError, match="Unsupported activity event"):
        with db.connection(path, write=True) as conn:
            activity.record_activity(conn, 999, "OTHER")


def test_concurrent_duplicates_create_one_lead_and_two_activities(path):
    def send(_index):
        try:
            return submit(path)
        except leads.LeadError as error:
            assert "already submitted" in str(error)
            return None

    with ThreadPoolExecutor(max_workers=4) as executor:
        successes = [lead_id for lead_id in executor.map(send, range(4)) if lead_id]
    assert len(successes) == leads.count_leads(db_path=path) == 1
    events = activity.list_activities(db_path=path)
    assert {event['event_type'] for event in events} == {'LEAD_CREATED', 'LEAD_SCORED'}
    assert all(event['lead_id'] == successes[0] for event in events)
