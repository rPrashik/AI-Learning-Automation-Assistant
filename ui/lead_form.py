"""Public, optional lead submission form."""

import os

import streamlit as st

from services.course_service import CourseError, list_courses
from services.automation_service import (
    ActivityError, ENQUIRY_CONFIRMATION_EMAIL_SENT, list_activities,
)
from services.lead_service import LeadError, submit_lead
from services.scoring_service import INTENT_POINTS, TIMELINE_POINTS
from utils.validators import EXPERIENCE_LEVELS

AREAS = (
    "Entrepreneurship", "Marketing", "Finance", "Sales", "Business Strategy",
    "Operations", "Human Resources", "Business Analytics", "Other",
)


def submit_enquiry() -> None:
    """Submit through the lead service and clear personal fields on success."""
    state = st.session_state
    state.pop("lead_result", None)
    try:
        lead_id = submit_lead(
            state.lead_name, state.lead_email, state.lead_area or "",
            phone=state.lead_phone, enquiry=state.lead_enquiry,
            consent=state.lead_consent,
            course_id=state.lead_course, experience_level=state.lead_experience,
            enrollment_intent=state.lead_intent, preferred_timeline=state.lead_timeline,
        )
    except (ValueError, LeadError) as error:
        state.lead_result = (False, str(error))
    else:
        try:
            email_sent = any(
                event["event_type"] == ENQUIRY_CONFIRMATION_EMAIL_SENT
                for event in list_activities(limit=5, offset=0, lead_id=lead_id)
            )
        except ActivityError:
            email_sent = False
        confirmation = (
            "Your enquiry has been submitted successfully. Details have been sent to your email."
            if email_sent else
            "Your enquiry has been submitted successfully. We couldn't confirm email delivery."
        )
        state.lead_result = (True, f"{confirmation} Lead ID: {lead_id}")
        for key in ("lead_name", "lead_email", "lead_phone", "lead_enquiry"):
            state[key] = ""
        state.lead_area = None
        state.lead_consent = False
        state.lead_course = None
        state.lead_experience = None
        state.lead_intent = "Just exploring"
        state.lead_timeline = "Not decided"


def show_enquiry_form(*, border: bool = True) -> None:
    """Render the existing enquiry flow on a public page."""
    if os.getenv("NIXIA_TEMPORARY_STORAGE") == "1":
        st.caption("Use synthetic contact details for this demo. Enquiries may be lost after a restart or redeployment.")
    else:
        st.caption("We store these details to review and follow up on your enquiry. Submitting is optional.")
    try:
        courses = list_courses()
    except CourseError as error:
        st.warning(str(error))
        return
    titles = {course["id"]: course["title"] for course in courses}
    if selected := st.session_state.pop("enquiry_prefill", None):
        if selected in titles:
            st.session_state.lead_course = selected

    if result := st.session_state.get("lead_result"):
        success, message = result
        (st.success if success else st.warning)(message)

    with st.form("lead_submission_form", border=border):
        st.subheader("Contact details")
        left, right = st.columns(2)
        left.text_input("Full name (required)", max_chars=101, key="lead_name")
        right.text_input("Email (required)", max_chars=255, key="lead_email")
        left.text_input("Phone (optional)", max_chars=41, key="lead_phone")
        st.subheader("Learning interests")
        if course_title := titles.get(st.session_state.get("lead_course")):
            st.caption(f"Selected course · {course_title}")
        left, right = st.columns(2)
        left.selectbox("Area of interest (required)", AREAS, index=None, key="lead_area")
        right.selectbox("Course (optional)", [None, *titles],
                        format_func=lambda value: titles.get(value, "No specific course"),
                        key="lead_course")
        left.selectbox("Experience level (optional)", EXPERIENCE_LEVELS, index=None,
                       key="lead_experience")
        right.selectbox("Enrollment intention", list(INTENT_POINTS), key="lead_intent")
        left.selectbox("Preferred timeline", list(TIMELINE_POINTS), key="lead_timeline")
        st.text_area("Enquiry (optional)", max_chars=1001, key="lead_enquiry")
        st.checkbox("I consent to storing these details for this enquiry.", key="lead_consent")
        st.form_submit_button("Submit enquiry", type="primary", on_click=submit_enquiry)
