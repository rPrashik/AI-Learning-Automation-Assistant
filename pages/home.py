"""Nixia landing page."""

import streamlit as st

from services.course_service import CATEGORIES, CourseError, list_courses
from ui.catalogue import CATEGORY_ICONS, course_card
from ui.chat_widget import set_chat_open
from ui.layout import explore, show_navigation

show_navigation()
with st.container(key="home_intro", gap="small"):
    st.title("Your next skill starts here.")
    st.write("Discover. Learn. Build Your Career.")
    st.caption("Find a course or build a learning plan around the role you want.")
    with st.container(horizontal=True):
        st.page_link("pages/courses.py", label="Browse the catalogue", icon=":material/school:")
        st.page_link("pages/roadmap.py", label="Build a learning roadmap", icon=":material/route:")

st.header("Featured courses")
st.caption("Demonstration courses and illustrative prices. They are independent of Codenixia and Udemy.")
try:
    courses = list_courses()
except CourseError as error:
    st.warning(str(error))
else:
    featured = (
        "Python Programming", "SQL for Data Analytics", "Business Fundamentals",
        "Digital Marketing Fundamentals", "Accounting for Beginners",
    )
    by_title = {course["title"]: course for course in courses}
    with st.container(horizontal=True, key="featured_grid"):
        for title in featured:
            if course := by_title.get(title):
                course_card(course, f"featured_{course['id']}")

st.header("What to Learn Next")
left, right = st.columns(2)
with left, st.container(border=True):
    st.subheader("AI Learning Assistant")
    st.write("Get a practical explanation or find catalogue courses that match the skills you want to learn.")
    st.button("Ask the assistant", icon=":material/chat:", on_click=set_chat_open, args=(True,))
with right, st.container(border=True):
    st.subheader("Personalized Learning Roadmap")
    st.write("Turn your target role and weekly study time into milestones, exercises, and projects.")
    st.page_link("pages/roadmap.py", label="Plan your next steps", icon=":material/route:")

st.header("Explore by Category")
with st.container(horizontal=True):
    for index, category in enumerate(CATEGORIES):
        if st.button(category, key=f"home_category_{index}", icon=CATEGORY_ICONS[category]):
            explore(catalogue_category=category)

with st.container(key="home_footer"):
    st.caption("Nixia · Course discovery and career learning")
