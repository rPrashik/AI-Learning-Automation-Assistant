from contextlib import closing
from pathlib import Path
import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

from database import db
from services import admin_service, auth_service, llm_service, roadmap_service
from services.automation_service import count_activities, list_activities
from services.course_service import compare_courses, get_course, list_courses
from services.lead_service import LeadError, count_leads, get_lead, submit_lead
from services.scoring_service import lead_priority, score_lead

APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture
def path(tmp_path, monkeypatch):
    database = tmp_path / "skillpath.db"
    monkeypatch.setenv("LEADS_DB_PATH", str(database))
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "synthetic-key")
    return database


def test_migration_preserves_existing_lead_and_activity(path):
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript("""
            CREATE TABLE leads (
                id INTEGER PRIMARY KEY, full_name TEXT, email TEXT, phone TEXT,
                area_of_interest TEXT, enquiry TEXT, consent INTEGER,
                status TEXT, created_at TEXT
            );
            INSERT INTO leads VALUES (
                42, 'Synthetic Learner', 'learner@example.com', NULL,
                'Marketing', NULL, 1, 'Contacted', '2026-01-01T00:00:00+00:00'
            );
            CREATE TABLE activity_logs (
                id INTEGER PRIMARY KEY, lead_id INTEGER REFERENCES leads(id),
                event_type TEXT CHECK(event_type IN ('LEAD_CREATED', 'LEAD_STATUS_UPDATED')),
                description TEXT, created_at TEXT
            );
            CREATE UNIQUE INDEX activity_one_creation
                ON activity_logs (lead_id) WHERE event_type = 'LEAD_CREATED';
            INSERT INTO activity_logs VALUES (
                5, 42, 'LEAD_CREATED', 'Lead created.', '2026-01-01T00:00:00+00:00'
            );
        """)
    db.initialize(path)
    db.initialize(path)
    lead = get_lead(42, db_path=path)
    assert lead["status"] == "Contacted" and lead["course_id"] is None
    assert lead["lead_score"] is None
    assert [event["id"] for event in list_activities(db_path=path)] == [5]
    assert len(list_courses(db_path=path)) == 18
    with db.connection(path) as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_catalogue_filters_details_and_comparison(path):
    all_courses = list_courses()
    assert len(all_courses) == 18
    assert len({course["category"] for course in all_courses}) == 6
    assert list_courses(search="'; drop table courses; --") == []
    [course] = list_courses(search="pandas", max_price=900, max_hours=18,
                            category="Data Science and AI", difficulty="Beginner")
    assert course["title"] == "Python for Data Science"
    assert get_course(course["id"]) == course
    ids = [course["id"] for course in all_courses[:3]]
    assert compare_courses(ids[::-1]) == all_courses[:3][::-1]
    with pytest.raises(ValueError):
        compare_courses([*ids, 999])
    [cheap] = list_courses(max_price=700, sort="price")
    assert cheap["title"] == "Business Fundamentals"
    with db.connection(path, write=True) as conn:
        conn.execute("UPDATE courses SET is_active = 0 WHERE id = ?", (course["id"],))
    assert get_course(course["id"]) is None
    assert len(list_courses()) == 17


def test_grounded_recommendation_only_uses_sqlite_facts(path, monkeypatch):
    [course] = list_courses(search="SQL for Data Analytics")

    def select(messages, **kwargs):
        assert course["title"] in messages[0].content
        assert "synthetic-key" not in messages[0].content
        assert kwargs["schema"]["title"] == "CourseSelection"
        return {"course_ids": [course["id"]]}

    monkeypatch.setattr(llm_service, "invoke_model", select)
    history = []
    reply = llm_service.generate_reply("Recommend a course for SQL.", history)
    assert "SQL for Data Analytics" in reply and "INR 799" in reply
    assert history == [("Recommend a course for SQL.", reply)]
    monkeypatch.setattr(llm_service, "invoke_model", lambda *_args, **_kwargs: {"course_ids": [999]})
    with pytest.raises(llm_service.ChatError, match="invalid course selection"):
        llm_service.generate_reply("Recommend a course for SQL.", history)
    assert len(history) == 1


def roadmap_result(course_id):
    return {
        "assessment": "Spreadsheet skills.", "required_skills": "Learn SQL.",
        "skill_gaps": "Joins.", "expected_outcomes": "Analyze a dataset.",
        "milestones": [
            {
                "start_week": start, "end_week": end, "title": "SQL practice",
                "exercise": "Query sales.", "project": "Build a report.",
                "outcome": "Explain the result.", "course_ids": [course_id],
            }
            for start, end in ((1, 2), (3, 4))
        ],
    }


def test_structured_roadmap_and_course_id_validation(path, monkeypatch):
    [course] = list_courses(search="SQL for Data Analytics")
    output = roadmap_result(course["id"])
    monkeypatch.setattr(roadmap_service, "invoke_model", lambda *_args, **_kwargs: output)
    plan = roadmap_service.generate_roadmap(
        background="Business graduate", target_role="Data Analyst", skills="Excel",
        experience="Beginner", hours_per_week=4, weeks=4, interests="SQL", budget=800,
    )
    assert plan["milestones"][0]["courses"] == [course]
    assert plan["milestones"][-1]["end_week"] == 4
    output["milestones"][0]["course_ids"] = [999]
    with pytest.raises(llm_service.ChatError, match="could not be validated"):
        roadmap_service.validate_roadmap(output, [course], 4)
    output["milestones"][0]["course_ids"] = []
    output["milestones"][0]["end_week"] = 4
    with pytest.raises(llm_service.ChatError, match="could not be validated"):
        roadmap_service.validate_roadmap(output, [course], 4)


@pytest.mark.parametrize(("score", "priority"), [
    (0, "Low"), (39, "Low"), (40, "Medium"), (69, "Medium"), (70, "High"), (100, "High"),
])
def test_priority_boundaries(score, priority):
    assert lead_priority(score) == priority


def test_course_specific_lead_score_events_and_authorized_analytics(path, monkeypatch):
    [course] = list_courses(search="SQL for Data Analytics")
    def submit(consent=True):
        return submit_lead(
            "Synthetic Learner", "learner@example.com", "Data Analytics",
            course_id=course["id"], enrollment_intent="Ready to enroll",
            preferred_timeline="Within one week", experience_level="Beginner",
            consent=consent,
        )
    with pytest.raises(ValueError, match="consent"):
        submit(False)
    lead_id = submit()
    assert score_lead("Ready to enroll", "Within one week", course["id"]) == (100, "High")
    lead = get_lead(lead_id)
    assert (lead["lead_score"], lead["lead_priority"], lead["course_id"]) == (
        100, "High", course["id"],
    )
    with pytest.raises(LeadError, match="already submitted"):
        submit()
    events = list_activities(lead_id=lead_id)
    assert {row["event_type"] for row in events} == {"LEAD_CREATED", "LEAD_SCORED"}
    assert all("learner@example.com" not in row["description"] for row in events)
    with pytest.raises(auth_service.AuthError):
        admin_service.dashboard_statistics("invalid", include_catalogue=True)
    password = "Demo123!"
    digest, salt = auth_service.create_password_hash(password)
    monkeypatch.setenv("ADMIN_USERNAME", "demo")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", digest)
    monkeypatch.setenv("ADMIN_PASSWORD_SALT", salt)
    monkeypatch.setenv("ADMIN_LOCKOUT_SECONDS", "300")
    monkeypatch.setenv("ADMIN_SESSION_SECONDS", "1800")
    verifier = auth_service.AdminAuth()
    monkeypatch.setattr(admin_service, "admin_auth", verifier)
    token = verifier.login("demo", password)
    stats = admin_service.dashboard_statistics(token, include_catalogue=True)
    assert stats["active_courses"] == 18 and stats["by_priority"]["High"] == 1
    assert stats["by_course"] == {course["title"]: 1}
    assert stats["by_category"] == {"Data Analytics": 1}
    [row] = admin_service.list_leads(token, course_id=course["id"], priority="High")
    assert row["id"] == lead_id and row["course_title"] == course["title"]


def test_course_validation_and_atomic_score_event_failure(path):
    with pytest.raises(ValueError, match="no longer available"):
        submit_lead("Synthetic Learner", "learner@example.com", "Finance",
                    course_id=999, consent=True)
    with db.connection(path, write=True) as conn:
        conn.execute("""
            CREATE TRIGGER reject_score AFTER INSERT ON activity_logs
            WHEN NEW.event_type = 'LEAD_SCORED'
            BEGIN SELECT RAISE(FAIL, 'private exception'); END
        """)
    with pytest.raises(LeadError, match="Lead storage is unavailable"):
        submit_lead("Synthetic Learner", "learner@example.com", "Finance", consent=True)
    assert count_leads() == count_activities() == 0


def test_home_to_course_to_prefilled_enquiry(path):
    app = AppTest.from_file(APP, default_timeout=15).run()
    assert not app.exception and app.title[0].value == "Your next skill starts here."
    app.text_input(key="global_course_query").set_value("pandas")
    next(button for button in app.button if button.label == "Search courses").click().run()
    assert not app.exception and app.title[0].value == "Explore Courses"
    assert "Python for Data Science" in [element.value for element in app.subheader]
    next(button for button in app.button if button.label == "View details").click().run()
    assert "Python for Data Science" in [element.value for element in app.header]
    next(button for button in app.button if button.label == "Enquire now").click().run()
    assert app.title[0].value == "Course Enquiry"
    [course] = list_courses(search="Python for Data Science")
    assert app.selectbox(key="lead_course").value == course["id"]
    assert not app.checkbox(key="lead_consent").value


def test_roadmap_page_displays_plan_and_links_to_catalogue(path, monkeypatch):
    [course] = list_courses(search="SQL for Data Analytics")
    plan = roadmap_service.validate_roadmap(roadmap_result(course["id"]), [course], 4)
    monkeypatch.setattr(roadmap_service, "generate_roadmap", lambda **_kwargs: plan)
    app = AppTest.from_file(APP, default_timeout=15).run().switch_page("pages/roadmap.py").run()
    assert not app.exception and app.title[0].value == "AI Learning Roadmap"
    next(field for field in app.text_input if field.label == "Education or professional background").set_value(
        "Business graduate"
    )
    next(field for field in app.text_input if field.label == "Target career role").set_value(
        "Data Analyst"
    )
    next(field for field in app.number_input if field.label == "Learning duration (weeks)").set_value(4)
    next(button for button in app.button if button.label == "Generate roadmap").click().run()
    assert not app.exception
    assert "Weeks 3 to 4" in [item.value for item in app.subheader]
    next(button for button in app.button if button.label == "View details").click().run()
    assert app.title[0].value == "Explore Courses"
    assert course["title"] in [item.value for item in app.header]


def test_top_category_navigation_applies_course_filter(path):
    app = AppTest.from_file(APP, default_timeout=15).run()
    app.button(key="nav_category_5").click().run()
    assert not app.exception and app.title[0].value == "Explore Courses"
    assert app.selectbox(key="catalogue_category").value == "Finance"
    titles = {item.value for item in app.subheader}
    assert "Accounting for Beginners" in titles
    assert "Python Programming" not in titles
    courses = list_courses(category="Finance")[:2]
    app.multiselect(key="compare_ids").set_value([item["id"] for item in courses]).run()
    assert not app.exception
    captions = [item.value for item in app.caption]
    assert captions.count("Prerequisites") == 2
    assert captions.count("Learning outcomes") == 2
