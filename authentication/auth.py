
"""JSON-backed authentication using scrypt password hashes.

Version 2.0.0
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import time

from participant_manager.paths import DATA_DIR

USERS_FILE = DATA_DIR / "users.json"

ROLES = ("admin", "champion")

# v2.0.0 - Password policy and scrypt configuration
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 64

MIN_PW_LEN = 8
MAX_PW_LEN = 128
TEMP_PASSWORD_DAYS = 7

_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


# v2.0.0 - User storage
def load_users() -> dict:
    if not USERS_FILE.exists():
        return {}

    try:
        return json.loads(USERS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"User database is invalid: {USERS_FILE}"
        ) from exc


def save_users(users: dict) -> None:
    """Save user records atomically with restrictive permissions."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    fd, temp_path = tempfile.mkstemp(dir=DATA_DIR)

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(users, file, indent=2)
            file.flush()
            os.fsync(file.fileno())

        os.chmod(temp_path, 0o600)
        os.replace(temp_path, USERS_FILE)
        os.chmod(USERS_FILE, 0o600)

    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)


# v2.0.0 - scrypt password hashing
def hash_password(password: str, salt: bytes) -> str:
    hashed = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )

    return base64.b64encode(hashed).decode("ascii")


def set_password(user: dict, password: str) -> None:
    salt = os.urandom(16)

    user["salt"] = base64.b64encode(salt).decode("ascii")
    user["pw_hash"] = hash_password(password, salt)


def verify_password(user: dict, password: str) -> bool:
    """Verify a password against a scrypt user record."""
    try:
        salt = base64.b64decode(user["salt"], validate=True)
        expected = user["pw_hash"]

        if not isinstance(expected, str):
            return False

        actual = hash_password(password or "", salt)

        return hmac.compare_digest(expected, actual)

    except (KeyError, ValueError, TypeError):
        return False


# v2.0.0 - User creation and verification
def add_user(username, password, role, location=None):
    username = (username or "").strip().lower()

    if not username:
        raise ValueError("Username is required.")

    if role not in ROLES:
        raise ValueError(f"Role must be one of {ROLES}.")

    users = load_users()

    if username in users:
        raise ValueError(f"User already exists: {username}")

    user = {
        "role": role,
        "location": location,
        "totp_enrolled": False,
        "fails": 0,
        "locked_until": 0,
        "must_change_password": False,
    }

    set_password(user, password)
    users[username] = user
    save_users(users)


def verify(username: str, password: str):
    """Return the dashboard user details for valid credentials."""
    username = (username or "").strip().lower()
    users = load_users()
    user = users.get(username)

    if not user:
        # Equalize password-hashing work for unknown usernames.
        hash_password(password or "", b"\0" * 16)
        return None

    if not verify_password(user, password or ""):
        return None

    return {
        "username": username,
        "role": user.get("role"),
        "location": user.get("location"),
    }


# v2.0.0 - Password validation
def validate_new_password(new: str, current: str | None = None):
    if len(new) < MIN_PW_LEN:
        return f"Password must be at least {MIN_PW_LEN} characters."

    if len(new) > MAX_PW_LEN:
        return f"Password must be at most {MAX_PW_LEN} characters."

    if not re.search(r"[A-Z]", new):
        return "Password must include an uppercase letter."

    if not re.search(r"[a-z]", new):
        return "Password must include a lowercase letter."

    if not re.search(r"\d", new):
        return "Password must include a number."

    if not any(not char.isalnum() and not char.isspace() for char in new):
        return "Password must include a special character."

    if current is not None and new == current:
        return "New password must differ from the current password."

    return None


# v2.0.0 - Temporary password management
def generate_temp_password():
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(16))
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))


def apply_temp_password(user: dict, password: str):
    set_password(user, password)
    user["must_change_password"] = True
    user["temp_expires"] = time.time() + TEMP_PASSWORD_DAYS * 86400
    user["fails"] = 0
    user["locked_until"] = 0


# v2.0.0 - User deletion
def delete_user(username):
    users = load_users()
    users.pop((username or "").strip().lower(), None)
    save_users(users)


# v2.0.0 - Apply temporary passwords and force first-login changes
def apply_temp_password(user: dict, password: str):
    set_password(user, password)
    user["must_change_password"] = True
    user["temp_expires"] = time.time() + TEMP_PASSWORD_DAYS * 86400
    user["fails"] = 0
    user["locked_until"] = 0


# v2.0.0 - Build a new user record
def new_user(password: str, role: str, location=None) -> dict:
    if role not in ROLES:
        raise ValueError(f"Role must be one of {ROLES}.")

    user = {
        "role": role,
        "location": location,
        "totp_enrolled": False,
        "fails": 0,
        "locked_until": 0,
        "must_change_password": True,
    }

    apply_temp_password(user, password)
    return user
