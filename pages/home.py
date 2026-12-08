"""Course.hub landing page."""

import streamlit as st

from services.course_service import CATEGORIES, CourseError, list_courses
from ui.catalogue import course_card
from ui.chat_widget import set_chat_open
from ui.layout import explore, show_navigation
from ui.lead_form import show_enquiry_form

show_navigation(home=True)
with st.container(key="home_intro", horizontal=True, vertical_alignment="center", gap="large"):
    with st.container(key="home_hero_copy", width=560, gap="medium"):
        st.html('<h1>Find your next skill.<br><span>Build it with AI.</span></h1>')
        st.write("Explore courses by skill, get help choosing a starting point, and build a learning plan around your goals.")
        with st.container(key="home_hero_actions", horizontal=True, gap="small"):
            if st.button("Browse the catalogue", type="primary", key="home_browse"):
                explore()
            st.button("Ask the AI", on_click=set_chat_open, args=(True,), key="home_hero_chat")
    with st.container(key="home_hero_plan", width=390, gap="small"):
        st.subheader("Your learning path")
        st.markdown(
            "1. **Choose a goal** · Pick a skill or career direction.\n"
            "2. **Find a course** · Compare options at your level.\n"
            "3. **Plan your time** · Turn your choice into a weekly roadmap."
        )
        st.page_link("pages/roadmap.py", label="Build a learning roadmap", icon=":material/route:")

with st.container(key="home_courses", gap="medium"):
    with st.container(horizontal=True, vertical_alignment="bottom", gap="medium"):
        with st.container(key="home_course_heading", width=680):
            st.header("Explore courses", anchor="explore-courses")
            st.caption("Find a course by skill or category. Prices are for demonstration.")
        query = st.text_input(
            "Search courses or skills", placeholder="Search courses or skills",
            label_visibility="collapsed", key="home_course_query", max_chars=150, width=260,
        )
    selected = st.pills(
        "Course category", ("All courses", *CATEGORIES), default="All courses",
        label_visibility="collapsed", key="home_course_category",
    )
    category = selected if selected in CATEGORIES else None
    try:
        courses = list_courses(search=query, category=category)
    except CourseError as error:
        st.warning(str(error))
    else:
        if not query.strip() and category is None:
            featured = {
                "Applied Machine Learning": 0, "Python Programming": 1,
                "SQL for Data Analytics": 2, "Full Stack Web Development": 3,
            }
            courses.sort(key=lambda course: featured.get(course["title"], len(featured)))
        if courses:
            with st.container(key="featured_grid"):
                for column, course in zip(st.columns(4), courses):
                    with column:
                        course_card(course, f"featured_{course['id']}", width="stretch")
            if len(courses) > 4 and st.button(f"View all {len(courses)} courses", key="home_all_courses"):
                explore(catalogue_search=query, catalogue_category=category or "All")
        else:
            st.info("No courses match your search and category.")

with st.container(key="home_how_it_works", gap="medium"):
    st.header("How it works", anchor="how-it-works")
    first, second, third = st.columns(3, gap="medium")
    with first, st.container(key="home_step_explore", border=True, gap="small"):
        st.subheader("1. Explore the catalogue")
        st.write("Find courses that fit your skill level, budget, and schedule.")
        st.html('<a class="section-action" href="#explore-courses">See courses</a>')
    with second, st.container(key="home_step_assistant", border=True, gap="small"):
        st.subheader("2. Ask the AI")
        st.write("Get course suggestions or a clear explanation of a new topic.")
        st.button("Ask the assistant", on_click=set_chat_open, args=(True,))
    with third, st.container(key="home_step_roadmap", border=True, gap="small"):
        st.subheader("3. Make a plan")
        st.write("Turn your goal and available study time into a weekly roadmap.")
        st.page_link("pages/roadmap.py", label="Build a roadmap")

with st.container(key="home_about", gap="medium"):
    intro, enquiry = st.columns([2, 3], gap="large", vertical_alignment="top")
    with intro, st.container(key="home_about_copy", gap="small"):
        st.header("About Course.hub", anchor="about")
        st.write("Explore courses, ask for guidance, or build a learning plan around your goals.")
        st.write("Have a course in mind? Send an enquiry with what you’d like to learn.")
    with enquiry, st.container(key="home_enquiry_card", border=True, gap="small"):
        st.subheader("Course enquiry")
        show_enquiry_form(border=False)

with st.container(key="home_footer"):
    st.caption("Course.hub · Course discovery and career learning")
