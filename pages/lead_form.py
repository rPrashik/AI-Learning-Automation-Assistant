"""Standalone course enquiry page."""

import streamlit as st

from ui.layout import show_navigation
from ui.lead_form import show_enquiry_form

show_navigation()
st.title("Course Enquiry")
show_enquiry_form()
