
"""Admin page for managing Champion accounts."""

import streamlit as st

from authentication import auth


# v2.1.0 - Render Champion account administration
def render_accounts_page():

    st.title("Champion Accounts")
    st.caption(
        "Manage Champion passwords and two-factor authentication."
    )

    users = auth.load_users()

    champions = sorted(
        username
        for username, details in users.items()
        if details.get("role") == "champion"
    )

    if not champions:
        st.info("No Champion accounts have been created yet.")
        return

    st.subheader("Account administration")
    

    rows = []

    for username in champions:
        details = users[username]

        rows.append({
            "Username": username,
            "Location": details.get("location") or "",
            "MFA": (
                "Enabled"
                if details.get("totp_enrolled")
                else "Pending"
            ),
            "Password status": (
                "Change required"
                if details.get("must_change_password")
                else "Active"
            )
        })

    st.dataframe(
        rows,
        use_container_width=True,
        hide_index=True
    )

    st.divider()

    selected = st.selectbox(
        "Select Champion account",
        champions,
        key="accounts_selected_champion"
    )

    details = users[selected]

    # st.write(f"**Username:** {selected}")
    # st.write(
    #     f"**MFA status:** "
    #     f"{'Enabled' if details.get('totp_enrolled') else 'Pending'}"
    # )

    # v2.1.0 - Separate password and MFA administration into tabs
    password_tab, mfa_tab = st.tabs([
        "Password",
        "MFA"
    ])

    # ---------------- Password tab ----------------

    with password_tab:

        st.subheader("Password reset")

        st.warning(
            "This generates a temporary password. "
            "The Champion must change it at their next login."
        )

        with st.form("champion_password_reset"):

            confirm_password = st.checkbox(
                f"I confirm the password reset for {selected}."
            )

            reset_password = st.form_submit_button(
                "Reset password",
                type="primary"
            )

        if reset_password:

            if not confirm_password:
                st.error("Please confirm the password reset.")

            else:
                users = auth.load_users()
                account = users.get(selected)

                if account is None:
                    st.error("Champion account not found.")

                else:
                    temporary_password = auth.generate_temp_password()

                    auth.apply_temp_password(
                        account,
                        temporary_password
                    )

                    auth.save_users(users)

                    st.session_state["champion_temp_password"] = {
                        "username": selected,
                        "password": temporary_password
                    }

                    st.success(
                        "Temporary password generated. "
                        "Copy it and provide it securely to the Champion."
                    )

        temporary = st.session_state.get(
            "champion_temp_password"
        )

        if temporary and temporary["username"] == selected:

            st.code(temporary["password"])

            st.caption(
                "This password is displayed in this session. "
                "Provide it to the Champion through a secure channel."
            )

            if st.button(
                "Clear temporary password",
                key="clear_champion_temp_password"
            ):
                del st.session_state["champion_temp_password"]
                st.rerun()

    # ---------------- MFA tab ----------------

    with mfa_tab:

        st.subheader("MFA reset")

        st.warning(
            "This removes the existing authenticator registration. "
            "The Champion will be required to enrol a new authenticator "
            "when they next log in."
        )

        with st.form("champion_mfa_reset"):

            confirm_mfa = st.checkbox(
                f"I confirm the MFA reset for {selected}."
            )

            reset_mfa = st.form_submit_button(
                "Reset MFA",
                type="primary"
            )

        if reset_mfa:

            if not confirm_mfa:
                st.error("Please confirm the MFA reset.")

            else:
                users = auth.load_users()
                account = users.get(selected)

                if account is None:
                    st.error("Champion account not found.")

                else:
                    account["totp_enrolled"] = False
                    account.pop("totp_secret", None)
                    account.pop("last_totp_step", None)

                    auth.save_users(users)

                    st.success(
                        f"MFA has been reset for {selected}. "
                        "They will enrol again at their next login."
                    )
