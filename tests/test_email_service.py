"""Synthetic tests for enquiry confirmation messages and SMTP handling."""

from contextlib import closing
from email.utils import parseaddr
import smtplib
import socket
import sqlite3
import sys
from types import SimpleNamespace

import pytest

from database import db
import config
from services import email_service
from services.automation_service import list_activities
from services.lead_service import LeadError, submit_lead


@pytest.fixture
def path(tmp_path, monkeypatch):
    target = tmp_path / "email-test.sqlite3"
    monkeypatch.setenv("LEADS_DB_PATH", str(target))
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    db.initialize(target)
    with email_service._RATE_LOCK:
        email_service._RECENT_ATTEMPTS.clear()
        email_service._RECIPIENT_ATTEMPTS.clear()
    yield target
    with email_service._RATE_LOCK:
        email_service._RECENT_ATTEMPTS.clear()
        email_service._RECIPIENT_ATTEMPTS.clear()


class FakeSMTP:
    instances = []
    failure = None

    def __init__(self, host, port, timeout):
        self.host, self.port, self.timeout = host, port, timeout
        self.messages = []
        self.started_tls = False
        self.login_details = None
        type(self).instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def ehlo(self):
        return 250, b"ok"

    def starttls(self, *, context):
        assert context.check_hostname
        assert context.verify_mode == 2
        self.started_tls = True

    def login(self, username, password):
        self.login_details = username, password
        if type(self).failure == "auth":
            raise smtplib.SMTPAuthenticationError(535, b"synthetic failure")

    def send_message(self, message):
        self.messages.append(message)
        if type(self).failure == "timeout":
            raise socket.timeout("synthetic timeout")
        return {}


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.instances = []
    FakeSMTP.failure = None
    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(
        email_service, "get_configuration_value",
        lambda name: {"SMTP_USERNAME": "owner@example.test",
                      "SMTP_APP_PASSWORD": "synthetic app password"}.get(name, ""),
    )
    return FakeSMTP


def _lead(path, *, email="learner@example.test", name="Synthetic Learner", **kwargs):
    return submit_lead(
        name, email, "Data Science and AI", consent=True,
        enquiry="Synthetic enquiry", db_path=path, **kwargs,
    )


def _stored_lead_without_email(path, monkeypatch):
    with monkeypatch.context() as scoped:
        scoped.setattr(email_service, "send_enquiry_confirmation", lambda *_a, **_kw: None)
        return _lead(path)


def test_message_uses_stored_details_and_excludes_internal_scoring():
    message = email_service.build_confirmation_message({
        "id": 73, "full_name": "Synthetic Learner", "email": "Learner@example.test",
        "course_title": "Python Programming", "experience_level": "Beginner",
        "preferred_timeline": "Within one month", "lead_score": 99,
        "lead_priority": "High",
    }, sender="owner@example.test")
    assert message["Subject"] == email_service.SUBJECT
    assert parseaddr(message["From"]) == (email_service.SENDER_NAME, "owner@example.test")
    assert message["To"] == "learner@example.test"
    body = message.get_content()
    for expected in ("Synthetic Learner", "Enquiry ID: 73", "Python Programming",
                     "Beginner", "Within one month", "Received Successfully"):
        assert expected in body
    assert "99" not in body and "High priority" not in body


def test_missing_optional_data_is_omitted():
    message = email_service.build_confirmation_message({
        "id": 1, "full_name": "Synthetic Learner", "email": "learner@example.test",
        "course_title": None, "experience_level": None, "preferred_timeline": None,
    }, sender="owner@example.test")
    body = message.get_content()
    assert "- Course:" not in body
    assert "- Experience Level:" not in body
    assert "- Preferred Timeline:" not in body


def test_email_credentials_read_from_streamlit_secrets(monkeypatch):
    monkeypatch.delenv("SMTP_APP_PASSWORD", raising=False)
    monkeypatch.setitem(
        sys.modules, "streamlit", SimpleNamespace(secrets={"SMTP_APP_PASSWORD": "synthetic"})
    )
    assert config.get_configuration_value("SMTP_APP_PASSWORD") == "synthetic"


def test_environment_credentials_take_precedence_over_streamlit_secrets(monkeypatch):
    monkeypatch.setenv("SMTP_APP_PASSWORD", "environment-value")
    monkeypatch.setitem(
        sys.modules, "streamlit", SimpleNamespace(secrets={"SMTP_APP_PASSWORD": "secret-value"})
    )
    assert config.get_configuration_value("SMTP_APP_PASSWORD") == "environment-value"


def test_smtp_uses_verified_starttls_bounded_timeout_and_authentication(path, smtp, monkeypatch):
    lead_id = _stored_lead_without_email(path, monkeypatch)
    assert email_service.send_enquiry_confirmation(lead_id, db_path=path)
    client, = smtp.instances
    assert (client.host, client.port, client.timeout) == ("smtp.gmail.com", 587, 10)
    assert client.started_tls
    assert client.login_details == ("owner@example.test", "syntheticapppassword")
    assert len(client.messages) == 1
    assert f"Enquiry ID: {lead_id}" in client.messages[0].get_content()


@pytest.mark.parametrize("address", ["bad-address", "learner@example.test\\nBcc:evil@example.test"])
def test_invalid_recipient_is_rejected_without_smtp(address, smtp):
    with pytest.raises(ValueError):
        email_service.build_confirmation_message({
            "id": 1, "full_name": "Synthetic Learner", "email": address,
        }, sender="owner@example.test")
    assert smtp.instances == []


def test_missing_credentials_fails_without_smtp(path, smtp, monkeypatch):
    lead_id = _stored_lead_without_email(path, monkeypatch)
    monkeypatch.setattr(email_service, "get_configuration_value", lambda _name: "")
    assert not email_service.send_enquiry_confirmation(lead_id, db_path=path)
    assert smtp.instances == []


@pytest.mark.parametrize("failure", ["timeout", "auth"])
def test_smtp_failure_does_not_remove_committed_lead_and_is_logged(path, smtp, failure):
    smtp.failure = failure
    lead_id = _lead(path)
    assert db.get_lead(lead_id, path)["email"] == "learner@example.test"
    events = [item["event_type"] for item in list_activities(db_path=path, lead_id=lead_id)]
    assert "ENQUIRY_CONFIRMATION_EMAIL_FAILED" in events


def test_successful_enquiry_records_sent_event(path, smtp):
    lead_id = _lead(
        path, course_id=1, experience_level="Beginner",
        preferred_timeline="Within one month",
    )
    assert db.get_lead(lead_id, path) is not None
    message = smtp.instances[0].messages[0]
    course = db.get_enquiry_confirmation_data(lead_id, path)
    body = message.get_content()
    assert f"Enquiry ID: {lead_id}" in body
    assert f"Course: {course['course_title']}" in body
    assert "Experience Level: Beginner" in body
    assert "Preferred Timeline: Within one month" in body
    events = [item["event_type"] for item in list_activities(db_path=path, lead_id=lead_id)]
    assert "ENQUIRY_CONFIRMATION_EMAIL_SENT" in events
    assert all("@" not in item["description"] for item in list_activities(db_path=path, lead_id=lead_id))


def test_duplicate_enquiry_does_not_send_a_second_email(path, smtp):
    lead_id = _lead(path)
    with pytest.raises(LeadError, match="already submitted"):
        _lead(path)
    assert len(smtp.instances) == 1
    assert len(smtp.instances[0].messages) == 1
    events = [item["event_type"] for item in list_activities(db_path=path, lead_id=lead_id)]
    assert events.count("ENQUIRY_CONFIRMATION_EMAIL_SENT") == 1


def test_invalid_email_submission_is_rejected_before_smtp(path, smtp):
    with pytest.raises(ValueError, match="valid email"):
        _lead(path, email="invalid-address")
    assert smtp.instances == []


def test_email_activity_failure_does_not_invalidate_saved_lead(path, smtp):
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("""
            CREATE TRIGGER fail_email_activity BEFORE INSERT ON activity_logs
            WHEN NEW.event_type LIKE 'ENQUIRY_CONFIRMATION_EMAIL_%'
            BEGIN SELECT RAISE(ABORT, 'synthetic activity failure'); END
        """)
    lead_id = _lead(path)
    assert db.get_lead(lead_id, path) is not None
    assert all(not item["event_type"].startswith("ENQUIRY_CONFIRMATION_EMAIL_")
               for item in list_activities(db_path=path, lead_id=lead_id))


def test_rate_limit_blocks_repeat_recipient():
    email_service._reserve_attempt("learner@example.test", now=1000)
    with pytest.raises(email_service.EmailRateLimitError):
        email_service._reserve_attempt("LEARNER@example.test", now=1001)


def test_global_rate_limit_is_bounded():
    for number in range(email_service.MAX_EMAILS_PER_MINUTE):
        email_service._reserve_attempt(f"learner{number}@example.test", now=2000)
    with pytest.raises(email_service.EmailRateLimitError):
        email_service._reserve_attempt("last@example.test", now=2000)


def test_legacy_activity_schema_migrates_and_preserves_rows(path):
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("DROP INDEX activity_email_event_support")
        conn.execute("ALTER TABLE activity_logs RENAME TO activity_logs_new")
        conn.execute("""
            CREATE TABLE activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER NOT NULL REFERENCES leads(id),
                event_type TEXT NOT NULL CHECK (event_type IN (
                    'LEAD_CREATED', 'LEAD_SCORED', 'LEAD_STATUS_UPDATED')),
                description TEXT NOT NULL, created_at TEXT NOT NULL)
        """)
        conn.execute("INSERT INTO leads (id, full_name, email, area_of_interest, consent, status, created_at) VALUES (1, 'Synthetic Learner', 'learner@example.test', 'Data Science and AI', 1, 'New', '2026-01-01')")
        conn.execute("INSERT INTO activity_logs VALUES (1, 1, 'LEAD_CREATED', 'Lead created.', '2026-01-01')")
        conn.execute("DROP TABLE activity_logs_new")
    db.initialize(path)
    events = list_activities(db_path=path, lead_id=1)
    assert [event["event_type"] for event in events] == ["LEAD_CREATED"]
    with db.connection(path, write=True) as conn:
        from services.automation_service import record_confirmation_email
        record_confirmation_email(conn, 1, True)
    assert "ENQUIRY_CONFIRMATION_EMAIL_SENT" in [
        event["event_type"] for event in list_activities(db_path=path, lead_id=1)
    ]
