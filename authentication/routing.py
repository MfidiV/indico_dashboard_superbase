import streamlit as st

from authentication.login_page import render_login


# v1.0.2 - Authenticate users and validate their roles
def get_current_user():
    user = st.session_state.get("user")

    if not user:
        render_login()
        st.stop()

    if user.get("role") not in ("admin", "champion"):
        st.session_state.pop("user", None)
        st.error("Invalid user role. Please sign in again.")
        st.stop()

    return user