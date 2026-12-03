"""Shared Streamlit course cards and navigation."""

import streamlit as st

CATEGORY_ICONS = {
    "Data Science and AI": ":material/psychology:",
    "Business and Management": ":material/business_center:",
    "Data Analytics": ":material/monitoring:",
    "Software Development": ":material/code:",
    "Digital Marketing": ":material/campaign:",
    "Finance": ":material/account_balance:",
}


def open_course(course_id: int) -> None:
    """Open the explorer with the selected detail record."""
    st.session_state.course_detail = course_id
    st.switch_page("pages/courses.py")


def enquire(course_id: int) -> None:
    """Open an enquiry with its course already selected."""
    st.session_state.enquiry_prefill = course_id
    st.switch_page("pages/lead_form.py")


def course_card(course: dict, key: str, *, width: int | str = 248) -> None:
    """Show catalogue facts and contextual navigation controls."""
    with st.container(border=True, key=f"course_tile_{key}", width=width, gap="small"):
        icon = CATEGORY_ICONS.get(course["category"], ":material/school:")
        with st.container(
            key=f"course_art_{key}", horizontal=True,
            horizontal_alignment="center", vertical_alignment="center",
        ):
            st.markdown(icon)
        st.caption(course["category"])
        with st.container(key=f"course_title_{key}"):
            st.subheader(course["title"])
        st.caption(f"{course['difficulty']} · {course['duration_hours']} hours")
        with st.container(key=f"course_summary_{key}"):
            st.write(course["description"])
        st.write(f"**INR {course['price']:,}** · Illustrative")
        details, enquiry = st.columns(2)
        if details.button("View details", key=f"{key}_details", width="stretch"):
            open_course(course["id"])
        if enquiry.button("Enquire now", key=f"{key}_enquire", width="stretch"):
            enquire(course["id"])
