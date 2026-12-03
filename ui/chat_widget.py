"""Compact Nixia chat using the existing session history and request pipeline."""

import streamlit as st

from config import get_google_api_key
from services import llm_service
from services.course_advisor import AdvisorReply, advise
from services.course_service import CourseError, list_courses
from ui.catalogue import enquire, open_course
from ui.chat_controls import allow_request, show_message
from utils.validators import MAX_QUESTION_CHARS, validate_question

GREETING = "Hii! I'm Nixia. How may I help you?"
ACTION_PAGES = {
    "courses": ("pages/courses.py", "Explore Courses"),
    "roadmap": ("pages/roadmap.py", "Open Learning Roadmap"),
    "enquiry": ("pages/lead_form.py", "Open Course Enquiry"),
}


def set_chat_open(is_open: bool) -> None:
    st.session_state.nixia_chat_open = is_open


def dismiss_hint() -> None:
    st.session_state.nixia_hint_dismissed = True


def clear_chat() -> None:
    """Clear shared chat text and private advisor references."""
    st.session_state.business_chat_history.clear()
    st.session_state.pop("nixia_advisor_state", None)


def advisor_invoke(messages, **kwargs):
    """Count each Gemini call, including intent extraction and selection."""
    if not allow_request():
        raise llm_service.ChatError("Chat request limit reached. Try again in a minute.")
    return llm_service.invoke_model(messages, **kwargs)


def submit_advisor_question(question, history, cards, context, conversation) -> None:
    """Record a validated advisor turn without changing the shared text format."""
    try:
        question = validate_question(question)
        with conversation:
            show_message("user", question, compact_key="pending")
            with st.spinner("Checking the catalogue..."):
                reply = advise(
                    question, previous_ids=context[0], focused_id=context[1],
                    invoke=advisor_invoke,
                )
    except (ValueError, CourseError, llm_service.ChatError) as error:
        st.warning(str(error))
        return
    answer = "\n\n".join(part for part in (reply.answer, reply.clarification) if part)
    history.append((question, answer))
    cards.append(reply)
    del history[:-llm_service.MAX_EXCHANGES]
    del cards[:-llm_service.MAX_EXCHANGES]
    if reply.context_ids:
        context = (reply.context_ids, reply.focused_id)
    st.session_state.nixia_advisor_state = (tuple(history), cards, context)
    st.rerun()


def show_recommendations(reply: AdvisorReply, courses: dict[int, dict], turn: int) -> None:
    """Render current SQLite facts and allow only existing page actions."""
    for course_id, reason in zip(reply.course_ids, reply.reasons):
        if course_id not in courses:
            continue
        course = courses[course_id]
        key = f"nixia_course_{turn}_{course_id}"
        with st.container(key=key, border=True, gap="xsmall"):
            st.markdown(f"**{course['title']}**")
            st.caption(f"{course['category']} \u00b7 {course['difficulty']}")
            st.caption(f"{course['duration_hours']} study hours \u00b7 INR {course['price']:,} illustrative")
            st.text("Skills: " + ", ".join(course["skills"].split(", ")[:4]))
            st.caption(reason)
            with st.container(horizontal=True, gap="xsmall"):
                if st.button("View Course", key=f"{key}_view"):
                    set_chat_open(False)
                    open_course(course_id)
                if st.button("Enquire Now", key=f"{key}_enquire"):
                    set_chat_open(False)
                    enquire(course_id)
    if reply.action in ACTION_PAGES:
        path, label = ACTION_PAGES[reply.action]
        if st.button(label, key=f"nixia_action_{turn}"):
            if reply.action == "courses":
                st.session_state.pop("course_detail", None)
                st.session_state.catalogue_prefill = {}
            set_chat_open(False)
            st.switch_page(path)


def show_chat_widget() -> None:
    """Render the launcher and, on request, its overlay chat."""
    is_open = st.session_state.get("nixia_chat_open", False)
    if not is_open and not st.session_state.get("nixia_hint_dismissed"):
        with st.container(key="nixia_chat_hint", horizontal=True,
                          vertical_alignment="center", gap="xsmall"):
            st.markdown("Can we help?")
            st.button("Dismiss chat hint", icon=":material/close:", type="tertiary",
                      key="nixia_dismiss_hint", on_click=dismiss_hint)

    with st.container(key="nixia_launcher", width="content"):
        st.button(
            "Minimize Nixia chat" if is_open else "Open Nixia chat",
            icon=":material/smart_toy:", type="primary", key="nixia_chat_toggle",
            on_click=set_chat_open, args=(not is_open,),
        )
    if not is_open:
        return

    history = st.session_state.setdefault("business_chat_history", [])
    saved_history, cards, context = st.session_state.get(
        "nixia_advisor_state", ((), [], ((), None)),
    )
    if saved_history != tuple(history):
        cards, context = [None] * len(history), ((), None)
    courses = {}
    if any(card and card.course_ids for card in cards):
        try:
            courses = {course["id"]: course for course in list_courses()}
        except CourseError:
            pass  # Keep the conversation readable when course cards are unavailable.
    has_key = bool(get_google_api_key())
    with st.container(key="nixia_chat_anchor", width="content"):
        with st.container(
            key="nixia_chat_panel", border=True, height=420, gap="xsmall",
        ):
            with st.container(key="nixia_chat_header", horizontal=True,
                              horizontal_alignment="distribute", vertical_alignment="center"):
                st.markdown(":material/smart_toy: **Nixia**  \nAI Learning Assistant", width="content")
                st.button(
                    "Minimize", icon=":material/remove:", type="tertiary",
                    key="close_nixia_chat", on_click=set_chat_open, args=(False,),
                )

            conversation = st.container(
                key="nixia_chat_messages", height="stretch", border=False, autoscroll=True,
                gap="xsmall",
            )
            with conversation:
                show_message("assistant", GREETING, compact_key="greeting")
                for index, (question, reply) in enumerate(history):
                    show_message("user", question, compact_key=f"question_{index}")
                    show_message("assistant", reply, compact_key=f"reply_{index}")
                    if card := cards[index]:
                        show_recommendations(card, courses, index)
                if not has_key:
                    st.info("Chat is currently unavailable.")
            st.button(
                "Clear Chat", key="nixia_clear_chat", type="tertiary",
                on_click=clear_chat, disabled=not history,
            )
            question = st.chat_input(
                "Type a message...", key="nixia_quick_question",
                max_chars=MAX_QUESTION_CHARS + 1, disabled=not has_key,
            )
            if has_key and question is not None:
                submit_advisor_question(question, history, cards, context, conversation)
