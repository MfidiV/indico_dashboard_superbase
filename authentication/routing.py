
# import streamlit as st

# from authentication.login_page import (
#     render_login,
#     render_logout
# )


# # v1.0.2 - Authenticate users and validate their roles
# def get_current_user():
#     user = st.session_state.get("user")

#     if not user:
#         render_login()
#         st.stop()

#     if user.get("role") not in ("admin", "champion"):
#         st.session_state.pop("user", None)
#         st.error("Invalid user role. Please sign in again.")
#         st.stop()

#     return user


# # v1.0.2 - Route authenticated users to their dashboards
# def route_user(user):
#     role = user["role"]

#     if role == "champion":
#         from champion_dashboard import render_champion_dashboard

#         with st.sidebar:
#             st.markdown(f"**{user['username']}** · Champion")
#             render_logout()

#         render_champion_dashboard()
#         st.stop()

#     if role == "admin":
#         return

#     st.error("You do not have permission to access this dashboard.")
#     st.stop()
import streamlit as st

from authentication.login_page import render_login


# v1.0.4 - Authenticate users and validate their roles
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


# v1.0.4 - Allow authenticated users into the shared application
def route_user(user):
    if user.get("role") not in ("admin", "champion"):
        st.error(
            "You do not have permission to access this dashboard."
        )
        st.stop()