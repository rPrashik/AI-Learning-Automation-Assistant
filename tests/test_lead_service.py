import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest

from database import db
from services import lead_service as leads


@pytest.fixture
def path(tmp_path):
    return tmp_path / "data" / "business_assistant.db"


def submit(path, **changes):
    details = {
        "full_name": "  Jos\u00e9 O'Neil-Singh ",
        "email": " TEST@EXAMPLE.COM ",
        "area_of_interest": " Marketing ",
        "consent": True,
        "db_path": path,
    }
    return leads.submit_lead(**(details | changes))


def test_create_and_initialize_again(path):
    db.initialize(path)
    assert path.is_file()
    lead_id = submit(path, phone="+91 98765-43210", enquiry="A sample")
    db.initialize(path)
    lead = leads.get_lead(lead_id, db_path=path)
    assert lead["email"] == "test@example.com"
    assert lead["full_name"] == "Jos\u00e9 O'Neil-Singh"
    assert lead["status"] == "New" and lead["consent"] == 1
    assert lead["phone"] == "+919876543210" and lead["enquiry"] == "A sample"
    assert datetime.fromisoformat(lead["created_at"]).utcoffset() == timedelta(0)
    assert leads.count_leads(db_path=path) == 1


@pytest.mark.parametrize("changes", [
    {"full_name": " "}, {"full_name": "X"}, {"email": ""},
    {"area_of_interest": ""}, {"email": "a..b@example.com"},
    {"email": "person@bad-domain"}, {"phone": "abc"},
    {"phone": "+91 123"}, {"phone": "+1234567890123456"},
    {"phone": "1234567("}, {"full_name": "a" * 101},
    {"email": "a" * 250 + "@example.com"}, {"area_of_interest": "a" * 101},
    {"enquiry": "a" * 1001}, {"consent": False}, {"consent": 1},
])
def test_reject_invalid_lead_before_storage(path, changes):
    with pytest.raises(ValueError):
        submit(path, **changes)
    assert not path.exists()


def test_optional_fields_and_missing_id(path):
    lead_id = submit(path, phone="  ", enquiry="")
    lead = leads.get_lead(lead_id, db_path=path)
    assert lead["phone"] is None and lead["enquiry"] is None
    assert leads.get_lead(lead_id + 1, db_path=path) is None


def test_duplicate_and_repeat_enquiries(path):
    lead_id = submit(path, phone="+91 98765 43210")
    with pytest.raises(leads.LeadError, match="already submitted"):
        submit(path, email="test@example.com", phone="+919876543210")
    submit(path, phone="+919876543210", enquiry="A different question")
    with db.connection(path) as conn:
        conn.execute(
            "UPDATE leads SET created_at = ? WHERE id = ?",
            ("2000-01-01T00:00:00+00:00", lead_id),
        )
    submit(path, phone="+919876543210", duplicate_window_seconds=15)
    assert leads.count_leads(db_path=path) == 3


def test_concurrent_duplicates(path):
    def send(_index):
        try:
            return submit(path)
        except leads.LeadError as error:
            assert "already submitted" in str(error)
            return None

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(send, range(4)))
    assert sum(result is not None for result in results) == 1
    assert leads.count_leads(db_path=path) == 1


def test_parameterized_storage_and_pagination(path):
    text = "'); DROP TABLE leads; --"
    keys = [submit(path, enquiry=value) for value in (text, "Second", "Third")]
    assert leads.get_lead(keys[0], db_path=path)["enquiry"] == text
    page = leads.list_leads(limit=2, offset=1, db_path=path)
    assert [lead["id"] for lead in page] == [keys[1], keys[0]]
    assert leads.count_leads(db_path=path) == 3


def test_rollback_and_safe_error(path):
    db.initialize(path)
    with db.connection(path) as conn:
        conn.execute("""
            CREATE TRIGGER reject_lead AFTER INSERT ON leads
            BEGIN SELECT RAISE(FAIL, 'private failure'); END
        """)
    with pytest.raises(leads.LeadError, match="Lead storage is unavailable") as err:
        submit(path)
    assert "private failure" not in str(err.value)
    assert leads.count_leads(db_path=path) == 0


def test_schema_constraints(path):
    lead_id = submit(path)
    for query, value in (
        ("UPDATE leads SET status = ? WHERE id = ?", "Invalid"),
        ("UPDATE leads SET consent = ? WHERE id = ?", 0),
    ):
        with pytest.raises(sqlite3.IntegrityError), db.connection(path) as conn:
            conn.execute(query, (value, lead_id))

