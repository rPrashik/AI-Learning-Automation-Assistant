"""Shared server-side limits for Streamlit AI requests."""

from __future__ import annotations

from collections import deque
from contextlib import nullcontext
from threading import Lock
from time import monotonic

import streamlit as st

from utils.validators import validate_question


def show_message(role: str, content: str, *, compact_key: str | None = None) -> None:
    """Render chat text and tables without embedding external images."""
    avatar = ":material/person:" if role == "user" else ":material/smart_toy:"
    row = nullcontext() if compact_key is None else st.container(
        key=f"nixia_{role}_bubble_{compact_key}", horizontal=True,
        horizontal_alignment="right" if role == "user" else "left",
    )
    with row, st.chat_message(
        role, avatar=avatar, width="content" if compact_key else "stretch",
    ):
        if role == "user":
            st.text(content)
        else:
            safe_markdown = content.replace("[", "&#91;").replace("<", "&lt;")
            st.markdown(safe_markdown, unsafe_allow_html=False)


def answer_question(
    question: str, history: llm_service.Conversation, conversation, *, compact: bool = False,
) -> None:
    """Validate and submit a question through the shared request budget."""
    from services import llm_service

    try:
        question = validate_question(question)
        if not allow_request():
            raise llm_service.ChatError("Chat request limit reached. Try again in a minute.")
        with conversation:
            show_message("user", question, compact_key="pending" if compact else None)
            with st.spinner("Preparing an answer..."):
                llm_service.generate_reply(question, history)
    except (ValueError, llm_service.ChatError) as error:
        st.warning(str(error))
    else:
        st.rerun()


@st.cache_resource(show_spinner=False)
def request_budget() -> tuple[Lock, deque]:
    """Share only request timestamps across browser sessions."""
    return Lock(), deque()


def allow_request() -> bool:
    """Reserve one of 5 session or 12 server requests per rolling minute."""
    lock, server_requests = request_budget()
    session_requests = st.session_state.setdefault("chat_request_times", deque())
    with lock:
        now = monotonic()
        for requests in (server_requests, session_requests):
            while requests and now - requests[0] >= 60:
                requests.popleft()
        if len(server_requests) >= 12 or len(session_requests) >= 5:
            return False
        server_requests.append(now)
        session_requests.append(now)
        return True
