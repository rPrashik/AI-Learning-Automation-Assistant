import pytest


@pytest.fixture(autouse=True)
def isolate_local_database_tests(request, monkeypatch):
    """Keep unit tests on temporary SQLite unless the live Turso test opts in."""
    if request.node.name == "test_turso_remote_schema_lead_scoring_activity_and_rollback":
        return
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")


@pytest.fixture(autouse=True)
def prevent_real_smtp(request, monkeypatch):
    """Keep regression tests from attempting outbound email."""
    if request.module.__name__.endswith("test_email_service"):
        return
    from services import email_service

    monkeypatch.setattr(email_service, "send_enquiry_confirmation", lambda *_a, **_kw: None)
