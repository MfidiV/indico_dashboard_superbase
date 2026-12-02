
"""Admin page for managing Champion accounts."""

import streamlit as st

from authentication import auth
from utils.audit_log import log_event


# v2.2.0 - Identify the administrator performing account actions.
def _get_admin_username():
    user = st.session_state.get("user")

    if isinstance(user, dict):
        return user.get("username") or user.get("email") or "unknown"

    if isinstance(user, str):
        return user

    return (
        st.session_state.get("username")
        or st.session_state.get("current_user")
        or "unknown"
    )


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
                admin_username = _get_admin_username()

                if account is None:
                    log_event(
                        "CHAMPION_PASSWORD_RESET",
                        username=admin_username,
                        role="admin",
                        result="failure",
                        details={
                            "target_username": selected,
                            "reason": "account_not_found"
                        }
                    )

                    st.error("Champion account not found.")

                else:
                    try:
                        temporary_password = auth.generate_temp_password()

                        auth.apply_temp_password(
                            account,
                            temporary_password
                        )

                        auth.save_users(users)

                        # v2.2.0 - Log the reset without recording the password.
                        log_event(
                            "CHAMPION_PASSWORD_RESET",
                            username=admin_username,
                            role="admin",
                            result="success",
                            details={
                                "target_username": selected,
                                "method": "temporary_password"
                            }
                        )

                        st.session_state["champion_temp_password"] = {
                            "username": selected,
                            "password": temporary_password
                        }

                        st.success(
                            "Temporary password generated. "
                            "Copy it and provide it securely to the Champion."
                        )

                    except Exception:
                        # v2.2.0 - Record failed administrative password resets.
                        log_event(
                            "CHAMPION_PASSWORD_RESET",
                            username=admin_username,
                            role="admin",
                            result="failure",
                            details={
                                "target_username": selected,
                                "reason": "password_reset_error"
                            }
                        )

                        st.error(
                            "The password reset failed. "
                            "Please check the application logs."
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
                admin_username = _get_admin_username()

                if account is None:
                    log_event(
                        "CHAMPION_MFA_RESET",
                        username=admin_username,
                        role="admin",
                        result="failure",
                        details={
                            "target_username": selected,
                            "reason": "account_not_found"
                        }
                    )

                    st.error("Champion account not found.")

                else:
                    try:
                        account["totp_enrolled"] = False
                        account.pop("totp_secret", None)
                        account.pop("last_totp_step", None)

                        auth.save_users(users)

                        # v2.2.0 - Log the MFA reset without recording MFA secrets.
                        log_event(
                            "CHAMPION_MFA_RESET",
                            username=admin_username,
                            role="admin",
                            result="success",
                            details={
                                "target_username": selected
                            }
                        )

                        st.success(
                            f"MFA has been reset for {selected}. "
                            "They will enrol again at their next login."
                        )

                    except Exception:
                        # v2.2.0 - Record failed administrative MFA resets.
                        log_event(
                            "CHAMPION_MFA_RESET",
                            username=admin_username,
                            role="admin",
                            result="failure",
                            details={
                                "target_username": selected,
                                "reason": "mfa_reset_error"
                            }
                        )

                        st.error(
                            "The MFA reset failed. "
                            "Please check the application logs."
                        )
