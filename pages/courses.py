"""Browse, inspect, and compare the SQLite course catalogue."""

import streamlit as st

from services.course_service import (
    CATEGORIES, DIFFICULTIES, CourseError, compare_courses, get_course, list_courses,
)
from ui.catalogue import course_card, enquire
from ui.layout import show_navigation

FILTERS = {
    "catalogue_search": "", "catalogue_category": "All",
    "catalogue_level": "All", "catalogue_price": 2000,
    "catalogue_hours": 50, "catalogue_sort": "title",
}


def clear_filters() -> None:
    for key, value in FILTERS.items():
        st.session_state[key] = value


def show_details(course_id: int) -> None:
    if st.button("Back to courses"):
        st.session_state.pop("course_detail", None)
        st.rerun()
    course = get_course(course_id)
    if course is None:
        st.warning("This course is no longer available.")
        return
    with st.container(key="home_intro"):
        st.caption(course["category"])
        st.header(course["title"])
        st.write(course["description"])
        st.caption(f"{course['difficulty']} · {course['duration_hours']} hours")
        st.write(f"**INR {course['price']:,}** · Illustrative price")
        if st.button("Enquire now", type="primary"):
            enquire(course_id)
    for label, key in (
        ("Prerequisites", "prerequisites"), ("Skills", "skills"),
        ("Syllabus", "syllabus"), ("Learning outcomes", "learning_outcomes"),
    ):
        st.subheader(label)
        if key == "syllabus":
            for section in course[key].split("; "):
                st.text(section)
        else:
            st.text(course[key])


@st.fragment
def show_catalogue() -> None:
    all_courses = list_courses()
    by_id = {item["id"]: item["title"] for item in all_courses}
    with st.expander("Compare courses", expanded=False):
        ids = st.multiselect(
            "Select up to three courses", by_id, format_func=by_id.get,
            max_selections=3, key="compare_ids",
        )
        if ids:
            with st.container(horizontal=True, key="course_comparison"):
                for course in compare_courses(ids):
                    with st.container(border=True, width=325, gap="small"):
                        st.subheader(course["title"])
                        st.write(f"**INR {course['price']:,}** · Illustrative")
                        st.caption(f"{course['difficulty']} · {course['duration_hours']} hours")
                        for label, field in (
                            ("Prerequisites", "prerequisites"), ("Skills", "skills"),
                            ("Learning outcomes", "learning_outcomes"),
                        ):
                            st.caption(label)
                            st.text(course[field])

    with st.container(key="catalogue_filters", border=True):
        search = st.text_input("Search by title or skill", max_chars=150, key="catalogue_search")
        left, middle, right = st.columns(3)
        category = left.selectbox("Category", ("All", *CATEGORIES), key="catalogue_category")
        level = middle.selectbox("Difficulty", ("All", *DIFFICULTIES), key="catalogue_level")
        labels = {"title": "Title A–Z", "price": "Lowest price", "duration": "Shortest duration"}
        sort = right.selectbox("Sort by", labels, format_func=labels.get, key="catalogue_sort")
        left, right = st.columns(2)
        price = left.slider("Maximum illustrative price (INR)", 0, 2000, step=50, key="catalogue_price")
        hours = right.slider("Maximum duration (hours)", 0, 50, key="catalogue_hours")
        st.button("Clear filters", on_click=clear_filters)
    matches = list_courses(
        search=search, category=None if category == "All" else category,
        difficulty=None if level == "All" else level, max_price=price, max_hours=hours,
        sort=sort,
    )
    if not matches:
        st.info("No courses match these filters. Try a different skill or clear the filters.")
        return
    st.caption(f"{len(matches)} courses")
    with st.container(horizontal=True, key="catalogue_grid"):
        for course in matches:
            course_card(course, f"catalogue_{course['id']}")


show_navigation()
st.title("Explore Courses")
st.caption("Demonstration catalogue. Prices are illustrative and no courses are sold here.")
prefill = st.session_state.pop("catalogue_prefill", None)
for key, value in FILTERS.items():
    st.session_state.setdefault(key, value)
if prefill is not None:
    clear_filters()
    st.session_state.update(prefill)
try:
    if course_id := st.session_state.get("course_detail"):
        show_details(course_id)
    else:
        show_catalogue()
except (CourseError, ValueError) as error:
    st.warning(str(error))
