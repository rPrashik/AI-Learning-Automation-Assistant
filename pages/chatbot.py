"""Session-local Streamlit interface for the AI Learning Assistant."""

import streamlit as st

from config import get_google_api_key
from ui.chat_controls import answer_question, show_message
from ui.layout import show_navigation
from utils.validators import MAX_QUESTION_CHARS

QUESTIONS = (
    "What is a business model?",
    "Explain SWOT analysis with an example.",
    "What is the difference between revenue and profit?",
    "How can someone start a business?",
    "What is market segmentation?",
    "Recommend a beginner course for learning SQL.",
)


show_navigation()
history = st.session_state.setdefault("business_chat_history", [])
with st.container(key="chat_intro", border=True, gap="small"):
    st.title("AI Learning Assistant")
    st.write("Ask for an explanation, a practical example, or help choosing a course.")
    st.caption("Use Course Enquiry for follow-up and keep contact details out of chat.")
    if st.button("Clear chat", key="clear_chat", disabled=not history, icon=":material/delete:"):
        history.clear()
        st.rerun()

has_key = bool(get_google_api_key())
if not has_key:
    st.info("Set GOOGLE_API_KEY in .env to enable chat.")

suggestion = None
if not history:
    st.subheader("Suggested questions")
    with st.container(horizontal=True):
        for index, question in enumerate(QUESTIONS):
            if st.button(question, key=f"suggest_{index}", disabled=not has_key, icon=":material/arrow_outward:"):
                suggestion = question

conversation = st.container(key="chat_conversation")
with conversation:
    for previous_question, reply in history:
        show_message("user", previous_question)
        show_message("assistant", reply)

question = st.chat_input(
    "Ask about a topic or course",
    max_chars=MAX_QUESTION_CHARS + 1,
    disabled=not has_key,
    key="business_question",
)
question = suggestion if suggestion is not None else question
if has_key and question is not None:
    answer_question(question, history, conversation)
