"""Streamlit entry point for the business automation assistant."""

from pathlib import Path

import streamlit as st

from config import load_config

st.set_page_config(page_title="Course.hub", page_icon=":material/school:", layout="wide")
load_config()

page = st.navigation(
    [
        st.Page("pages/home.py", title="Home", icon=":material/home:"),
        st.Page("pages/courses.py", title="Explore Courses", icon=":material/school:"),
        st.Page("pages/chatbot.py", title="AI Learning Assistant", visibility="hidden"),
        st.Page("pages/roadmap.py", title="AI Learning Roadmap", icon=":material/route:"),
        st.Page("pages/lead_form.py", title="Course Enquiry", icon=":material/mail:"),
        st.Page("pages/admin.py", title="Admin Dashboard", icon=":material/dashboard:"),
    ],
    position="hidden",
)
st.html(Path(__file__).resolve().parent / "ui" / "skillpath.css")
with st.container(key="skillpath_shell", width=1360, gap="small"):
    page.run()
