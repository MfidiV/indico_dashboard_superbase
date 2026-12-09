
import streamlit as st

from authentication.login_page import (
    authenticated_screen,
    render_login,
)


# v2.0.0 - Enforce completed password and MFA authentication.
# v2.3.0 - Allow Admin, Coordinator, and Champion roles.
def get_current_user():
    user = st.session_state.get("user")

    if not user or not user.get("mfa_verified"):
        st.session_state.pop("user", None)
        render_login()
        st.stop()

    # v2.3.0 - Include Coordinator in the supported roles.
    if user.get("role") not in ("admin", "coordinator", "champion"):
        st.session_state.pop("user", None)
        st.error("Invalid user role. Please sign in again.")
        st.stop()

    authenticated_screen()

    return user


# v1.0.4 - Validate dashboard role access.
# v2.3.0 - Allow all three supported roles through routing.
def route_user(user):
    if user.get("role") not in ("admin", "coordinator", "champion"):
        st.error("You do not have permission to access this dashboard.")
        st.stop()
