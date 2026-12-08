"""Native navigation and shared presentation for Nixia."""

import streamlit as st

from services.course_service import CATEGORIES
from ui.chat_widget import show_chat_widget


def explore(**filters: str) -> None:
    """Send the selected header filters to the existing course explorer."""
    st.session_state.catalogue_prefill = filters
    st.session_state.pop("course_detail", None)
    st.switch_page("pages/courses.py")


def show_navigation() -> None:
    """Present responsive site navigation on every page."""
    with st.container(key="site_nav", horizontal=True, vertical_alignment="center", gap="small"):
        with st.container(key="site_brand", width="content"):
            st.page_link("pages/home.py", label="Nixia", icon=":material/school:")
        if st.button("Explore Courses", key="nav_explore"):
            explore()
        with st.container(key="site_search", width=395):
            with st.form("global_course_search", border=False):
                with st.container(horizontal=True, vertical_alignment="center", gap="xsmall"):
                    query = st.text_input(
                        "Search the course catalogue", label_visibility="collapsed",
                        placeholder="Search courses or skills", max_chars=150,
                        key="global_course_query", width=230,
                    )
                    submit = st.form_submit_button("Search courses", icon=":material/search:")
                if submit:
                    explore(catalogue_search=query)
        for route, label in (
            ("roadmap", "AI Learning Roadmap"),
            ("lead_form", "Course Enquiry"), ("admin", "Admin"),
        ):
            st.page_link(f"pages/{route}.py", label=label)

    with st.container(key="category_nav", horizontal=True, gap="small"):
        for index, category in enumerate(CATEGORIES):
            if st.button(category, key=f"nav_category_{index}"):
                explore(catalogue_category=category)
        show_chat_widget()
