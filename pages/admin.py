"""Authenticated Streamlit dashboard backed by the admin service."""

from contextlib import contextmanager
from datetime import UTC, datetime

import streamlit as st

from database.db import LEAD_STATUSES
from services import admin_service as admin
from services.auth_service import (
    MAX_PASSWORD_LENGTH,
    PASSWORD_LENGTH_GUIDANCE,
    AuthError,
    admin_auth,
    credentials,
)
from services.automation_service import ActivityError
from services.course_service import CourseError, list_courses
from services.lead_service import LeadError
from services.scoring_service import INTENT_POINTS, PRIORITIES, TIMELINE_POINTS
from ui.layout import show_navigation

PAGE_SIZE = 20
REFRESH_SECONDS = 10
LEAD_COLUMNS = {
    "id": "Lead ID", "full_name": "Full name", "email": "Email", "phone": "Phone",
    "course_title": "Selected course", "enrollment_intent": "Enrollment intention",
    "preferred_timeline": "Learning timeline", "lead_score": "Lead score",
    "lead_priority": "Lead priority", "status": "Status", "created_at": "Submitted (UTC)",
}


@st.cache_resource(show_spinner=False)
def has_chart_dependencies() -> bool:
    """Check whether native chart and table dependencies can load."""
    try:
        import pandas
        import pyarrow
    except (ImportError, OSError, AttributeError):
        return False
    return True


def show_table(rows: list[dict]) -> None:
    """Render a table even when Windows blocks the dataframe libraries."""
    if has_chart_dependencies():
        st.dataframe(rows, hide_index=True)
        return

    def cell(value: object) -> str:
        # Numeric entities prevent record text from introducing Markdown syntax.
        return "".join(
            char if char.isalnum() or char == " " else f"&#{ord(char)};"
            for char in " ".join(str(value).split())
        )

    data = [list(rows[0]), ["---"] * len(rows[0])]
    data.extend([[cell(value) for value in row.values()] for row in rows])
    st.markdown("\n".join("| " + " | ".join(row) + " |" for row in data))


def show_distribution(counts: dict[str, int], label: str) -> None:
    """Display counts as native chart bars or native progress bars."""
    if not counts:
        st.caption("No course enquiries to show.")
        return
    if has_chart_dependencies():
        st.bar_chart({label: list(counts), "Leads": list(counts.values())},
                     x=label, y="Leads")
        return
    maximum = max(counts.values()) or 1
    for category, count in counts.items():
        st.text(f"{category} ({count})")
        st.progress(count / maximum)


def login() -> None:
    """Authenticate through the shared verifier and discard the password."""
    state = st.session_state
    state.pop("admin_login_error", None)
    try:
        state.admin_token = admin_auth.login(
            state.admin_username.strip(), state.admin_password
        )
    except AuthError as error:
        state.admin_login_error = str(error)
    finally:
        state.admin_password = ""


def show_login() -> None:
    """Render only setup guidance or the sign-in form."""
    if credentials() is None:
        st.info(
            "Set up an administrator locally with setup_admin.py, then restart Streamlit. "
            + PASSWORD_LENGTH_GUIDANCE
        )
        return
    with st.container(key="admin_login_shell", border=True):
        if message := st.session_state.pop("admin_login_error", None):
            st.error(message)
        with st.form("admin_login", border=False):
            st.subheader("Administrator sign-in")
            st.text_input("Username", max_chars=101, key="admin_username")
            st.text_input(
                "Password", type="password", max_chars=MAX_PASSWORD_LENGTH + 1,
                key="admin_password",
            )
            st.form_submit_button("Log in", type="primary", on_click=login)


def page_offset(key: str) -> int:
    """Convert a page number to the backend offset."""
    page = st.number_input("Page", min_value=1, max_value=1_000_000, step=1, key=key)
    return (int(page) - 1) * PAGE_SIZE


def reset_lead_page() -> None:
    """Start new searches and filters on the first page."""
    st.session_state.admin_lead_page = 1
    st.session_state.pop("admin_selected_lead", None)


def end_session(message: str | None = None) -> None:
    """Discard the admin session and rerender the unprotected sign-in view."""
    state = st.session_state
    if token := state.pop("admin_token", None):
        admin_auth.logout(token)
    for key in ("admin_search", "admin_selected_lead", "admin_notice"):
        state.pop(key, None)
    if message:
        state.admin_login_error = message
    st.rerun()


@contextmanager
def authorized_refresh():
    """Reauthorize before every fragment read, including timed reruns."""
    try:
        token = st.session_state.get("admin_token")
        admin_auth.require_session(token)
        yield token
    except AuthError:
        end_session("Your session ended. Log in again.")
    except (LeadError, ActivityError, ValueError) as error:
        st.error(str(error))


@st.fragment(run_every=REFRESH_SECONDS)
def live_overview() -> None:
    with authorized_refresh() as token:
        show_statistics(token)


@st.fragment(run_every=REFRESH_SECONDS)
def live_leads(filters: dict) -> None:
    with authorized_refresh() as token:
        rows = admin.list_leads(token, **filters)
        if rows:
            show_table([
                {label: row[key] if row[key] is not None else ""
                 for key, label in LEAD_COLUMNS.items()}
                for row in rows
            ])
        else:
            st.info("No leads match this page and filter.")


@st.fragment(run_every=REFRESH_SECONDS)
def live_activities(offset: int) -> None:
    with authorized_refresh() as token:
        events = admin.list_activities(token, offset=offset, limit=PAGE_SIZE)
        if events:
            show_table([
                {"Activity ID": event["id"], "Lead ID": event["lead_id"],
                 "Event": event["event_type"], "Description": event["description"],
                 "Timestamp (UTC)": event["created_at"]}
                for event in events
            ])
        else:
            st.info("No activity records on this page.")


def show_statistics(token: str) -> None:
    """Display live totals and charts based on the dashboard summary."""
    stats = admin.dashboard_statistics(token, include_catalogue=True)
    refreshed_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    st.caption(f"Current SQLite data · Refreshes every {REFRESH_SECONDS} seconds · Last updated {refreshed_at}")
    counts = stats["by_status"]
    priority = stats["by_priority"]
    metrics = (
        ("Total Leads", stats["total_leads"]), ("High Priority Leads", priority["High"]),
        ("Medium Priority Leads", priority["Medium"]), ("Low Priority Leads", priority["Low"]),
        ("New Leads", counts["New"]), ("Contacted Leads", counts["Contacted"]),
        ("Closed Leads", counts["Closed"]), ("Active Courses", stats["active_courses"]),
        ("Total Activities", stats["total_activities"]),
    )
    with st.container(key="admin_kpis", horizontal=True):
        for index, (label, value) in enumerate(metrics):
            key = ("priority_high", "priority_medium", "priority_low")[index - 1] if 1 <= index <= 3 else f"kpi_{index}"
            with st.container(key=key, width=200):
                st.metric(label, value)
    if not stats["total_leads"]:
        st.info("No leads have been submitted yet.")
        return
    left, right = st.columns(2)
    with left:
        st.subheader("Leads by area of interest")
        show_distribution(stats["by_interest"], "Interest")
    with right:
        st.subheader("Leads by status")
        show_distribution(counts, "Status")
    left, right = st.columns(2)
    with left:
        st.subheader("Leads by priority")
        show_distribution(priority, "Priority")
    with right:
        st.subheader("Course enquiries by category")
        show_distribution(stats["by_category"], "Category")
    st.subheader("Most enquired-about courses")
    if stats["by_course"]:
        show_distribution(stats["by_course"], "Course")
        show_table([{"Course": title, "Enquiries": count}
                    for title, count in stats["by_course"].items()])
    else:
        st.caption("No course-specific enquiries yet.")
    st.subheader("Submissions over time (UTC)")
    if has_chart_dependencies():
        st.vega_lite_chart(
            [{"Date": date, "Leads": count} for date, count in stats["by_date"].items()],
            {
                "mark": {"type": "line", "point": True},
                "encoding": {
                    "x": {"field": "Date", "type": "temporal", "scale": {"type": "utc"}},
                    "y": {"field": "Leads", "type": "quantitative"},
                },
            },
        )
    else:
        show_table([{"Date (UTC)": date, "Leads": count}
                    for date, count in stats["by_date"].items()])


def show_leads(token: str) -> None:
    """Search and paginate leads, then manage the selected record."""
    titles = {course["id"]: course["title"] for course in list_courses()}
    with st.container(border=True, key="catalogue_filters"):
        search = st.text_input(
            "Search by name, email, or interest", max_chars=255,
            key="admin_search", on_change=reset_lead_page,
        )
        left, middle, right = st.columns(3)
        status = left.selectbox(
            "Filter by status", ("All", *LEAD_STATUSES), key="admin_filter",
            on_change=reset_lead_page,
        )
        course_id = middle.selectbox(
            "Filter by course", [None, *titles], format_func=lambda key: titles.get(key, "All"),
            key="admin_course_filter", on_change=reset_lead_page,
        )
        priority = right.selectbox(
            "Filter by priority", ("All", *PRIORITIES), key="admin_priority_filter",
            on_change=reset_lead_page,
        )
    filters = {
        "search": search, "status": None if status == "All" else status,
        "offset": page_offset("admin_lead_page"), "limit": PAGE_SIZE,
        "course_id": course_id, "priority": None if priority == "All" else priority,
    }
    live_leads(filters)
    # Keep the editor out of the timer so its draft survives table refreshes.
    if "admin_selected_lead" not in st.session_state:
        first = admin.list_leads(token, **(filters | {"limit": 1}))
        st.session_state.admin_selected_lead = first[0]["id"] if first else None
    lead_id = st.number_input(
        "Lead ID to manage", min_value=1, max_value=2**53 - 1,
        step=1, key="admin_selected_lead", value=None,
        help="Enter the ID of a lead from the table to view or update it.",
    )
    if lead_id is None:
        return
    lead = admin.get_lead(token, lead_id)
    if lead is None:
        st.warning("This lead is no longer available.")
        return
    with st.expander("Lead details"):
        priority_colors = {"High": "red", "Medium": "orange", "Low": "green"}
        status_colors = {"New": "blue", "Contacted": "violet", "Closed": "green"}
        with st.container(horizontal=True):
            st.badge(lead["status"], color=status_colors.get(lead["status"], "gray"))
            st.badge(
                f"{lead['lead_priority']} priority" if lead["lead_priority"] else "Unscored",
                color=priority_colors.get(lead["lead_priority"], "gray"),
            )
        st.text(f"Phone: {lead['phone'] or 'Not provided'}")
        st.text(f"Enquiry: {lead['enquiry'] or 'Not provided'}")
        st.text(f"Experience: {lead['experience_level'] or 'Not provided'}")
        st.text(f"Intention: {lead['enrollment_intent'] or 'Not recorded'}")
        st.text(f"Timeline: {lead['preferred_timeline'] or 'Not recorded'}")
        st.text(f"Score: {lead['lead_score'] if lead['lead_score'] is not None else 'Unscored'}")
        history = admin.list_activities(token, lead_id=lead_id)
        if history:
            show_table([{"Event": event["event_type"], "Timestamp (UTC)": event["created_at"]}
                        for event in history])
    with st.form(f"status_{lead_id}_{lead['status']}"):
        st.subheader("Update lead status")
        new_status = st.selectbox(
            "New status", LEAD_STATUSES, index=LEAD_STATUSES.index(lead["status"])
        )
        if st.form_submit_button("Update status", type="primary"):
            changed = admin.update_lead_status(token, lead_id, new_status)
            st.session_state.admin_notice = (
                "Status updated." if changed else "Status already set."
            )
            st.rerun()


show_navigation(on_admin_page=True)
st.title("Admin Dashboard")
token = st.session_state.get("admin_token")
if token is None:
    show_login()
    st.stop()

try:
    admin_auth.require_session(token)
    with st.container(horizontal=True):
        st.button("Refresh now", key="admin_manual_refresh", icon=":material/refresh:")
        if st.button("Log out", key="admin_logout"):
            end_session()
    if message := st.session_state.pop("admin_notice", None):
        st.success(message)

    overview, leads, activity = st.tabs(["Overview", "Leads", "Activity logs"])
    with overview:
        live_overview()
    with leads:
        with st.expander("How lead scores are calculated"):
            st.write("Intention and timeline points are added to 20 points for a selected course.")
            st.text("Intention: " + ", ".join(f"{key} {value}" for key, value in INTENT_POINTS.items()))
            st.text("Timeline: " + ", ".join(f"{key} {value}" for key, value in TIMELINE_POINTS.items()))
            st.write("High 70–100 · Medium 40–69 · Low 0–39. Historical records may be unscored.")
        try:
            show_leads(token)
        except ValueError as error:
            st.warning(str(error))
    with activity:
        live_activities(page_offset("admin_activity_page"))
except AuthError:
    end_session("Your session ended. Log in again.")
except (LeadError, ActivityError, CourseError) as error:
    st.error(str(error))
