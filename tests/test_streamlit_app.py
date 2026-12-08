from pathlib import Path
from unittest.mock import Mock

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from services import admin_service, auth_service, llm_service
from services.automation_service import count_activities
from services.course_advisor import AdvisorReply
from services.lead_service import count_leads, submit_lead
from ui import chat_widget


APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    database = tmp_path / "interface.db"
    monkeypatch.setenv("LEADS_DB_PATH", str(database))
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "mock-key")
    monkeypatch.setenv("ADMIN_LOCKOUT_SECONDS", "300")
    monkeypatch.setenv("ADMIN_SESSION_SECONDS", "1800")
    for key in ("ADMIN_USERNAME", "ADMIN_PASSWORD_HASH", "ADMIN_PASSWORD_SALT"):
        monkeypatch.setenv(key, "")
    verifier = auth_service.AdminAuth()
    monkeypatch.setattr(auth_service, "admin_auth", verifier)
    monkeypatch.setattr(admin_service, "admin_auth", verifier)
    st.cache_resource.clear()
    return database


@pytest.fixture
def password(workspace, monkeypatch):
    password = "synthetic streamlit password"
    digest, salt = auth_service.create_password_hash(password)
    monkeypatch.setenv("ADMIN_USERNAME", "demo")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", digest)
    monkeypatch.setenv("ADMIN_PASSWORD_SALT", salt)
    return password


def open_page(name):
    return AppTest.from_file(APP, default_timeout=20).run().switch_page(
        f"pages/{name}.py"
    ).run()


def click(app, label):
    return next(button for button in app.button if button.label == label).click().run()


def test_navigation_and_missing_configuration(workspace, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    app = open_page("chatbot")
    assert not app.exception and app.title[0].value == "AI Learning Assistant"
    assert app.chat_input[0].proto.disabled
    app.switch_page("pages/lead_form.py").run()
    assert not app.exception and app.title[0].value == "Course Enquiry"
    app.switch_page("pages/admin.py").run()
    assert not app.exception and app.title[0].value == "Admin Dashboard"
    assert "setup_admin.py" in app.info[0].value
    assert not app.metric and count_leads(db_path=workspace) == 0


def test_chat_validation_history_clear_and_session_isolation(workspace, monkeypatch):
    def respond(question, history):
        reply = "| Term | Meaning |\n| --- | --- |\n| Sales | Revenue |"
        history.append((question, reply))
        return reply

    mock = Mock(side_effect=respond)
    monkeypatch.setattr(llm_service, "generate_reply", mock)
    app = open_page("chatbot")
    app.chat_input[0].set_value(" " * 3).run()
    assert not mock.called
    app.chat_input[0].set_value("x" * 2001).run()
    assert "2,000" in app.warning[0].value and not mock.called
    click(app, "What is a business model?")
    assert not app.exception and len(app.chat_message) == 2
    assert "| Term | Meaning |" in app.chat_message[1].markdown[0].value
    app.chat_input[0].set_value("Give another example.").run()
    assert len(app.chat_message) == 4 and mock.call_count == 2
    assert app.session_state.business_chat_history[0][0] == "What is a business model?"
    app.run()
    assert mock.call_count == 2
    assert not open_page("chatbot").chat_message
    click(app, "Clear chat")
    assert not app.chat_message and not app.session_state.business_chat_history


def test_chat_rate_limit_and_untrusted_markup(workspace, monkeypatch):
    def respond(question, history):
        response = "![image](https://example.com/pixel) <iframe>"
        history.append((question, response))
        return response

    mock = Mock(side_effect=respond)
    monkeypatch.setattr(llm_service, "generate_reply", mock)
    app = open_page("chatbot")
    for index in range(6):
        app.chat_input[0].set_value(f"Question {index}?").run()
    assert "request limit" in app.warning[0].value
    assert mock.call_count == 5
    rendered = app.chat_message[1].markdown[0].value
    assert "![" not in rendered and "<iframe>" not in rendered


def test_floating_chat_opens_in_place_and_shares_history(workspace, monkeypatch):
    monkeypatch.setattr(
        chat_widget, "advise", lambda *_args, **_kwargs: AdvisorReply("A sample reply.", "exact_match")
    )
    app = AppTest.from_file(APP).run()
    assert not app.chat_input
    assert any(item.value == "Can we help?" for item in app.markdown)
    click(app, "Dismiss chat hint")
    assert not any(item.value == "Can we help?" for item in app.markdown)
    click(app, "Open Course.hub chat")
    assert not app.exception and app.title[0].value == "Your next skill starts here."
    greeting = app.chat_message[0].markdown[0].value
    assert "How can I help?" in greeting
    assert {
        "nixia_start_roadmap", "nixia_start_explore", "nixia_start_enquiry",
        "nixia_start_recommendation", "nixia_start_topic",
    }.issubset({button.key for button in app.button})
    app.chat_input(key="nixia_quick_question").set_value("What is revenue?").run()
    assert app.chat_message[-1].markdown[0].value == "A sample reply."
    click(app, "Minimize")
    assert not app.chat_message
    click(app, "Open Course.hub chat")
    assert app.chat_message[-1].markdown[0].value == "A sample reply."
    click(app, "Minimize Course.hub chat")
    app.switch_page("pages/chatbot.py").run()
    assert app.chat_message[-1].markdown[0].value == "A sample reply."
    click(app, "Open Course.hub chat")
    app.switch_page("pages/courses.py").run()
    assert app.title[0].value == "Explore Courses"
    assert app.chat_message[-1].markdown[0].value == "A sample reply."
    click(app, "Clear Chat")
    assert not app.session_state.business_chat_history


def test_lead_form_validation_consent_duplicate_and_activity(workspace):
    app = open_page("lead_form")
    app.text_input(key="lead_name").set_value("Example Person")
    app.text_input(key="lead_email").set_value("invalid")
    app.selectbox(key="lead_area").select("Marketing")
    click(app, "Submit enquiry")
    assert "Explicit consent" in app.warning[0].value
    app.checkbox(key="lead_consent").check()
    click(app, "Submit enquiry")
    assert "valid email" in app.warning[0].value
    app.text_input(key="lead_email").set_value("person@example.com")
    click(app, "Submit enquiry")
    assert "Lead ID: 1" in app.success[0].value
    assert app.text_input(key="lead_name").value == ""
    assert not app.checkbox(key="lead_consent").value
    app.text_input(key="lead_name").set_value("Example Person")
    app.text_input(key="lead_email").set_value("person@example.com")
    app.selectbox(key="lead_area").select("Marketing")
    app.checkbox(key="lead_consent").check()
    click(app, "Submit enquiry")
    assert "already submitted" in app.warning[0].value
    assert count_leads(db_path=workspace) == 1
    assert count_activities(db_path=workspace) == 2
    assert not app.dataframe


def log_in(app, password):
    app.text_input(key="admin_username").set_value("demo")
    app.text_input(key="admin_password").set_value(password)
    return click(app, "Log in")


def test_admin_authorization_statistics_search_status_and_logout(workspace, password):
    submit_lead("Example Person", "person@example.com", "Sales",
                consent=True, db_path=workspace)
    app = open_page("admin")
    assert not app.metric and not app.dataframe
    log_in(app, "incorrect")
    assert "Invalid login" in app.error[0].value
    assert not app.metric and app.text_input(key="admin_password").value == ""
    log_in(app, password)
    assert not app.exception
    assert [metric.value for metric in app.metric] == ["1", "0", "0", "1", "1", "0", "0", "18", "2"]
    other = open_page("admin")
    assert not other.metric and not other.dataframe
    app.text_input(key="admin_search").set_value("missing").run()
    assert "No leads match" in [item.value for item in app.info][0]
    app.text_input(key="admin_search").set_value("person@").run()
    app.selectbox(key="admin_filter").select("New").run()
    next(box for box in app.selectbox if box.label == "New status").select("Contacted")
    click(app, "Update status")
    assert [metric.value for metric in app.metric] == ["1", "0", "0", "1", "0", "1", "0", "18", "3"]
    assert count_activities(db_path=workspace) == 3
    token = app.session_state.admin_token
    click(app, "Log out")
    assert not app.metric and not app.dataframe
    with pytest.raises(auth_service.AuthError):
        auth_service.admin_auth.require_session(token)


def test_empty_dashboard_and_expired_session(password, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(auth_service, "monotonic", lambda: clock[0])
    app = log_in(open_page("admin"), password)
    assert [metric.value for metric in app.metric] == ["0"] * 7 + ["18", "0"]
    assert "No leads have been submitted yet." in [item.value for item in app.info]
    clock[0] += 1800
    app.run()
    assert not app.metric and not app.dataframe
    assert "session ended" in app.error[0].value


def test_admin_refresh_reads_new_database_rows_and_preserves_filters(workspace, password):
    app = log_in(open_page("admin"), password)
    app.selectbox(key="admin_priority_filter").select("High").run()
    from services.course_service import list_courses

    [course] = list_courses(search="SQL for Data Analytics", db_path=workspace)
    lead_id = submit_lead(
        "Fresh Learner", "fresh@example.com", "Data Analytics", consent=True,
        phone="+91 98765 43210", course_id=course["id"],
        enrollment_intent="Ready to enroll", preferred_timeline="Within one week",
        db_path=workspace,
    )
    click(app, "Refresh now")
    assert not app.exception and app.selectbox(key="admin_priority_filter").value == "High"
    metrics = {item.label: item.value for item in app.metric}
    assert metrics["Total Leads"] == metrics["High Priority Leads"] == "1"
    assert metrics["Total Activities"] == "2"
    assert any("Last updated" in item.value and "10 seconds" in item.value for item in app.caption)
    app.number_input(key="admin_selected_lead").set_value(lead_id).run()
    assert any("Score: 100" in item.value for item in app.text)


def test_forged_and_logged_out_tokens_cannot_restore_dashboard(workspace, password):
    app = open_page("admin")
    app.session_state.admin_token = "f" * 43
    app.run()
    assert not app.metric and not app.dataframe

    log_in(app, password)
    old_token = app.session_state.admin_token
    click(app, "Log out")
    app.session_state.admin_token = old_token
    app.run()
    assert not app.metric and not app.dataframe
    assert "session ended" in app.error[0].value


def test_course_advisor_to_enquiry_to_admin(workspace, password, monkeypatch):
    from services.automation_service import list_activities
    from services.course_service import list_courses

    [course] = list_courses(search="SQL for Data Analytics", db_path=workspace)
    course_id = course["id"]

    def provider(_messages, *, schema, **_kwargs):
        if schema["title"] == "AdvisorIntent":
            return {"intent": "recommendation", "skills": ["SQL"]}
        return {"course_ids": [course_id]}

    monkeypatch.setattr(llm_service, "invoke_model", provider)
    public = open_page("courses")
    click(public, "Open Course.hub chat")
    public.chat_input(key="nixia_quick_question").set_value("Recommend an SQL course").run()
    public.button(key=f"nixia_course_0_{course_id}_view").click().run()
    assert course["title"] in [item.value for item in public.header]
    click(public, "Enquire now")
    assert public.selectbox(key="lead_course").value == course_id
    # AppTest needs an explicit page selection for subsequent widget reruns.
    public.switch_page("pages/lead_form.py")
    public.text_input(key="lead_name").set_value("Audit Demo")
    public.text_input(key="lead_email").set_value("auditor@example.com")
    public.selectbox(key="lead_area").select("Business Analytics")
    public.selectbox(key="lead_intent").select("Ready to enroll")
    public.selectbox(key="lead_timeline").select("Within one week")
    public.checkbox(key="lead_consent").check()
    click(public, "Submit enquiry")
    assert "Lead ID: 1" in public.success[0].value

    private = open_page("admin")
    assert not private.metric and not private.dataframe
    log_in(private, password)
    assert {item.label: item.value for item in private.metric}["High Priority Leads"] == "1"
    next(box for box in private.selectbox if box.label == "New status").select("Contacted")
    click(private, "Update status")
    assert {item.label: item.value for item in private.metric}["Contacted Leads"] == "1"
    assert [event["event_type"] for event in list_activities(db_path=workspace)] == [
        "LEAD_STATUS_UPDATED", "LEAD_SCORED", "LEAD_CREATED",
    ]
