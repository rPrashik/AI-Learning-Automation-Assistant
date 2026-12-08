"""Generate and display a session-local personalized learning roadmap."""

import streamlit as st

from config import get_google_api_key
from services.course_service import CourseError
from services.roadmap_service import EXPERIENCE_LEVELS, generate_roadmap
from ui.catalogue import course_card
from ui.chat_controls import allow_request
from ui.layout import show_navigation

show_navigation()
st.title("AI Learning Roadmap")
st.caption("Build a study plan around your target role, experience, and available time.")
has_key = bool(get_google_api_key())
if not has_key:
    st.info("Set GOOGLE_API_KEY in .env to enable roadmaps.")

with st.form("roadmap_profile"):
    st.subheader("Learning profile")
    left, right = st.columns(2)
    background = left.text_input("Education or professional background", max_chars=351)
    target = right.text_input("Target career role", max_chars=121, placeholder="Example: Data Analyst")
    skills = left.text_input("Existing skills (optional)", max_chars=351)
    level = right.selectbox("Experience level", EXPERIENCE_LEVELS)
    hours = left.number_input("Study hours per week", 1, 40, 5)
    weeks = right.number_input("Learning duration (weeks)", 2, 52, 12)
    interests = left.text_input("Learning interests (optional)", max_chars=251)
    budget = right.number_input("Budget per course in INR (optional)", 0, 100_000, value=None)
    st.caption("Keep this focused on learning. Leave out names, emails, and phone numbers.")
    submitted = st.form_submit_button("Generate roadmap", type="primary", disabled=not has_key)

if submitted:
    from services.llm_service import ChatError

    try:
        if not background.strip() or not target.strip():
            raise ValueError("Enter your background and target role.")
        if not allow_request():
            raise ChatError("AI request limit reached. Try again in a minute.")
        with st.spinner("Building your study plan..."):
            result = generate_roadmap(
                background=background, target_role=target, skills=skills,
                experience=level, hours_per_week=hours, weeks=weeks,
                interests=interests, budget=budget,
            )
    except (ChatError, CourseError, ValueError) as error:
        st.warning(str(error))
    else:
        st.session_state.learning_roadmap = (target.strip(), hours, weeks, result)

if saved := st.session_state.get("learning_roadmap"):
    role, hours, weeks, roadmap = saved
    st.header("Your learning plan")
    st.text(f"{role} | {weeks} weeks | {hours} hours per week")
    with st.container(key="roadmap_summary", border=True):
        for label, key in (
            ("Starting point", "assessment"), ("Required skills", "required_skills"),
            ("Skill gaps", "skill_gaps"), ("Expected learning outcomes", "expected_outcomes"),
        ):
            st.subheader(label)
            st.text(roadmap[key])
    for index, step in enumerate(roadmap["milestones"]):
        with st.container(border=True, key=f"roadmap_step_{index}"):
            st.caption(f"Milestone {index + 1}")
            st.subheader(f"Weeks {step['start_week']} to {step['end_week']}")
            st.text(step["title"])
            for label, key in (("Practice", "exercise"), ("Project", "project"), ("Outcome", "outcome")):
                st.text(f"{label}: {step[key]}")
            if step["courses"]:
                st.caption("Optional demonstration courses")
                with st.container(horizontal=True):
                    for course in step["courses"]:
                        course_card(course, f"roadmap_{index}_{course['id']}")
