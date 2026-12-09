"""Version 2.0.0 - Login and mandatory TOTP MFA."""

import threading
import time

import streamlit as st

from authentication import auth, mfa

MAX_FAILS = 5
LOCKOUT_SECONDS = 300
IDLE_TIMEOUT = 30 * 60

_lock = threading.Lock()


# v2.0.0 - Layout
def _narrow():
    """Centred column so forms stay compact on the wide app layout.

    Widen or narrow by changing the ratios, e.g. [1, 1.5, 1] or [2, 3, 2].
    """
    _, col, _ = st.columns([1, 2, 1])
    return col


# v2.0.0 - Account lockout
def is_locked(user):
    return user.get("locked_until", 0) > time.time()


def register_failure(users, username):
    user = users[username]
    user["fails"] = user.get("fails", 0) + 1

    if user["fails"] >= MAX_FAILS:
        user["locked_until"] = time.time() + LOCKOUT_SECONDS
        user["fails"] = 0

    auth.save_users(users)


def reset_failures(user):
    user["fails"] = 0
    user["locked_until"] = 0


# v2.0.0 - Session management
def clear_session():
    for key in (
        "stage",
        "user",
        "auth_username",
        "pending_secret",
        "last_active",
    ):
        st.session_state.pop(key, None)


def logout():
    clear_session()
    st.rerun()


def after_password_stage(user):
    return "mfa_verify" if user.get("totp_enrolled") else "mfa_setup"


def _pending_username():
    """Username of the user who passed the password step.

    If the session lost it (or the account was removed meanwhile), restart
    from the sign-in screen instead of raising a KeyError.
    """
    username = st.session_state.get("auth_username")

    if not username or username not in auth.load_users():
        clear_session()
        st.rerun()

    return username


# v2.0.0 - Complete authentication after MFA
def complete_login(username):
    stored_user = auth.load_users()[username]

    st.session_state.user = {
        "username": username,
        "role": stored_user["role"],
        "location": stored_user.get("location"),
        "mfa_verified": True,
    }

    st.session_state.stage = "authenticated"
    st.session_state.last_active = time.time()

    st.session_state.pop("auth_username", None)
    st.session_state.pop("pending_secret", None)


# v2.0.0 - Password login
def login_screen():
    st.title("Sign in")

    # Shown once after an idle timeout (see authenticated_screen)
    if st.session_state.pop("expired", False):
        st.warning("You were signed out due to inactivity.")

    with st.form("login"):
        username = st.text_input("Username").strip().lower()
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")

    if not submitted:
        return

    with _lock:
        users = auth.load_users()
        user = users.get(username)

        if user and is_locked(user):
            st.error("Account temporarily locked. Try again later.")
            return

        verified_user = auth.verify(username, password)

        if verified_user:
            if (
                user.get("must_change_password")
                and user.get("temp_expires", 0) < time.time()
            ):
                st.error(
                    "Your temporary password has expired. "
                    "Please ask the administrator for a new one."
                )
                return

            reset_failures(user)
            auth.save_users(users)

            st.session_state.auth_username = username

            if user.get("must_change_password"):
                st.session_state.stage = "force_change"
            else:
                st.session_state.stage = after_password_stage(user)

            st.rerun()

        else:
            if user:
                register_failure(users, username)
            else:
                # Equalise timing for unknown accounts
                auth.hash_password(password or "", b"\0" * 16)

            st.error("Invalid username or password.")


# v2.0.0 - Forced first-login password change
def force_change_screen():
    username = _pending_username()

    st.title("Choose a new password")

    st.info(
        "You are using a temporary password. "
        "Set your own password before continuing."
    )

    with st.form("force_change"):
        new_password = st.text_input("New password", type="password")
        confirm_password = st.text_input(
            "Confirm new password",
            type="password",
        )
        submitted = st.form_submit_button("Save password")

    if submitted:
        error = None

        with _lock:
            users = auth.load_users()
            user = users[username]

            if new_password != confirm_password:
                error = "Passwords do not match."
            else:
                error = auth.validate_new_password(new_password)

            if not error and auth.verify_password(user, new_password):
                error = (
                    "New password must differ from the temporary password."
                )

            if not error:
                auth.set_password(user, new_password)
                user["must_change_password"] = False
                user.pop("temp_expires", None)
                auth.save_users(users)

        if error:
            st.error(error)
        else:
            st.session_state.stage = after_password_stage(user)
            st.rerun()

    if st.button("Cancel"):
        logout()


# v2.0.0 - TOTP enrollment
def mfa_setup_screen():
    username = _pending_username()

    st.title("Set up two-factor authentication")

    st.write(
        "Scan this QR code using an authenticator app "
        "(Google Authenticator, Microsoft Authenticator, "
        "Authy, 1Password, etc.), then enter the six-digit "
        "code to enable MFA."
    )

    # The secret lives only in this session until it is confirmed;
    # it is never written to disk before that.
    if "pending_secret" not in st.session_state:
        st.session_state.pending_secret = mfa.generate_secret()

    secret = st.session_state.pending_secret
    uri = mfa.provisioning_uri(secret, username)

    st.image(mfa.generate_qr_code(uri), width=200)

    with st.expander("Can't scan? Enter the key manually"):
        st.write("Enter this key manually in your authenticator app:")
        st.code(secret)

    with st.form("mfa_enrollment"):
        # max_chars=7 so a code pasted as "123 456" is not truncated
        code = st.text_input("Authenticator code", max_chars=7)
        submitted = st.form_submit_button("Verify and enable MFA")

    if submitted:
        step = mfa.verify_code(secret, code)

        if step is None:
            st.error("Code incorrect or expired. Try the next code.")
        else:
            with _lock:
                users = auth.load_users()
                user = users[username]

                user["totp_secret"] = mfa.encrypt_secret(secret)
                user["totp_enrolled"] = True
                user["last_totp_step"] = step

                auth.save_users(users)

            complete_login(username)
            st.rerun()

    if st.button("Cancel"):
        logout()


# v2.0.0 - TOTP verification
def _check_mfa_login(username, code):
    """Validate the login code. Shows the error itself; returns True on success."""
    with _lock:
        users = auth.load_users()
        user = users[username]

        if is_locked(user):
            st.error("Account temporarily locked. Try again later.")
            return False

        try:
            secret = mfa.decrypt_secret(user["totp_secret"])
        except Exception:
            st.error(
                "Unable to access your MFA secret. "
                "Please contact the administrator."
            )
            return False

        step = mfa.verify_code(
            secret,
            code,
            user.get("last_totp_step", 0),
        )

        if step is None:
            register_failure(users, username)
            st.error("Invalid authenticator code.")
            return False

        user["last_totp_step"] = step
        reset_failures(user)
        auth.save_users(users)

    return True


def mfa_verify_screen():
    username = _pending_username()

    st.title("Two-factor verification")

    st.write(
        "Enter the six-digit code from your authenticator app."
    )

    with st.form("mfa_verification"):
        code = st.text_input("Authenticator code", max_chars=7)
        submitted = st.form_submit_button("Verify")

    if submitted and _check_mfa_login(username, code):
        complete_login(username)
        st.rerun()

    if st.button("Cancel"):
        logout()


# v2.0.0 - Password change with password and TOTP verification
def change_password_page():
    username = st.session_state.user["username"]

    with _narrow():
        st.header("Change password")

        with st.form("change_password", clear_on_submit=True):
            current = st.text_input("Current password", type="password")
            code = st.text_input("Authenticator code", max_chars=7)
            new = st.text_input("New password", type="password")
            confirm = st.text_input("Confirm new password", type="password")

            submitted = st.form_submit_button("Change password")

        if not submitted:
            return

        error = (
            auth.validate_new_password(new, current)
            if new == confirm
            else "Passwords do not match."
        )

        if not error:
            with _lock:
                users = auth.load_users()
                user = users.get(username)

                if user is None:
                    error = "Account not found."

                elif is_locked(user):
                    error = "Account temporarily locked. Try again later."

                else:
                    password_valid = auth.verify_password(user, current)

                    try:
                        secret = mfa.decrypt_secret(user["totp_secret"])
                        step = mfa.verify_code(
                            secret,
                            code,
                            user.get("last_totp_step", 0),
                        )
                    except Exception:
                        step = None

                    if not password_valid or step is None:
                        register_failure(users, username)
                        error = (
                            "Current password or authenticator code "
                            "is incorrect."
                        )
                    else:
                        auth.set_password(user, new)
                        user["last_totp_step"] = step
                        reset_failures(user)
                        auth.save_users(users)

        if error:
            st.error(error)
        else:
            st.success("Password updated successfully.")


# v2.0.0 - Authenticated session timeout
def authenticated_screen():
    now = time.time()
    last_active = st.session_state.get("last_active", now)

    if now - last_active > IDLE_TIMEOUT:
        clear_session()
        # The message is displayed by login_screen after the rerun
        st.session_state["expired"] = True
        st.rerun()

    st.session_state.last_active = now


# v2.0.0 - Login stage router
def render_login():
    stage = st.session_state.get("stage")

    if stage == "force_change":
        force_change_screen()

    elif stage == "mfa_setup":
        mfa_setup_screen()

    elif stage == "mfa_verify":
        mfa_verify_screen()

    else:
        login_screen()


# v2.0.0 - Logout
def render_logout():
    if st.button("Log out"):
        logout()