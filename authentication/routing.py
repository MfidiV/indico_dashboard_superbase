
import streamlit as st

from authentication.login_page import (
    authenticated_screen,
    render_login,
)

# v2.0.0 - Enforce completed password and MFA authentication
def get_current_user():
    user = st.session_state.get("user")

    if not user or not user.get("mfa_verified"):
        st.session_state.pop("user", None)
        render_login()
        st.stop()

    if user.get("role") not in ("admin", "champion"):
        st.session_state.pop("user", None)
        st.error("Invalid user role. Please sign in again.")
        st.stop()

    authenticated_screen()

    return user


# v1.0.4 - Validate dashboard role access
def route_user(user):
    if user.get("role") not in ("admin", "champion"):
        st.error("You do not have permission to access this dashboard.")
        st.stop()
