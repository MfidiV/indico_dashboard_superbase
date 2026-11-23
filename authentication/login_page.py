import streamlit as st

from authentication import auth


# v1.0.2 - Handle user login
def render_login():
    _, mid, _ = st.columns([1, 1, 1])

    with mid:
        st.title("Sign in")

        with st.form("login"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")

            submitted = st.form_submit_button(
                "Sign in",
                use_container_width=True
            )

        if submitted:
            user = auth.verify(username, password)

            if user:
                st.session_state.user = user
                st.rerun()
            else:
                st.error("Invalid username or password")


# v1.0.2 - Handle user logout
def render_logout():
    if st.button("Log out"):
        st.session_state.pop("user", None)
        st.rerun()