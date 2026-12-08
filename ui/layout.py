"""Native navigation and shared presentation for Course.hub."""

import streamlit as st

from ui.chat_widget import show_chat_widget


def explore(**filters: str) -> None:
    """Send the selected filters to the existing course explorer."""
    st.session_state.catalogue_prefill = filters
    st.session_state.pop("course_detail", None)
    st.switch_page("pages/courses.py")


def show_navigation(*, home: bool = False, on_admin_page: bool = False) -> None:
    """Present responsive site navigation on every page."""
    with st.container(key="site_nav", horizontal=True, vertical_alignment="center", gap="small"):
        with st.container(key="site_brand", width="content"):
            st.html(
                '<a class="coursehub-wordmark" href="./" aria-label="Course.hub home">'
                'Course<span class="coursehub-wordmark-dot">.</span>'
                '<span class="coursehub-wordmark-hub">hub</span></a>'
            )
        prefix = "" if home else "./"
        with st.container(key="site_section_links"):
            st.html(
                '<nav class="section-links" aria-label="Homepage sections">'
                f'<a href="{prefix}#explore-courses">Explore courses</a>'
                f'<a href="{prefix}#how-it-works">How it works</a>'
                f'<a href="{prefix}#about">About</a>'
                '</nav>'
            )

        with st.container(key="site_actions", horizontal=True, vertical_alignment="center",
                          width="content", gap="small"):
            if not on_admin_page:
                with st.container(key="site_admin_login", width="content"):
                    st.page_link("pages/admin.py", label="Admin login", icon=":material/lock:")
            show_chat_widget()
