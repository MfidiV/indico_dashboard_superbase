"""JSON-backed user authentication with salted PBKDF2 password hashes."""
import hashlib
import hmac
import json
import secrets

from participant_manager.paths import DATA_DIR

USERS_FILE = DATA_DIR / "users.json"
ROLES = ("admin", "champion")
ITERATIONS = 200_000


def _hash(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS).hex()


def load_users() -> dict:
    try:
        return json.loads(USERS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_users(users: dict):
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    USERS_FILE.write_text(json.dumps(users, indent=2), encoding="utf-8")


def add_user(username, password, role, location=None):
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    users = load_users()
    salt = secrets.token_hex(16)
    users[username.strip().lower()] = {
        "salt": salt,
        "password_hash": _hash(password, bytes.fromhex(salt)),
        "role": role,
        "location": location,
    }
    save_users(users)


def verify(username: str, password: str):
    """Return username, role and location for valid credentials; otherwise None."""
    username = (username or "").strip().lower()
    user = load_users().get(username)
    if not user:
        _hash(password or "", b"\x00" * 16)
        return None
    expected = user["password_hash"]
    given = _hash(password or "", bytes.fromhex(user["salt"]))
    if hmac.compare_digest(expected, given):
        return {"username": username, "role": user["role"], "location": user.get("location")}
    return None


def delete_user(username):
    users = load_users()
    users.pop(username.strip().lower(), None)
    save_users(users)
