
"""MFA helpers for the Indico Dashboard.

Version 2.0.0
- TOTP secret generation and verification.
- QR-code provisioning.
- Fernet encryption of secrets at rest.
- TOTP replay protection.
"""

import base64
import hmac
import io
import os
import time

import pyotp
import qrcode
from cryptography.fernet import Fernet

from participant_manager.paths import DATA_DIR

# v2.0.0 - MFA configuration
ISSUER = "CHPC Events Dashboard"
KEY_FILE = DATA_DIR / ".totp.key"


# v2.0.0 - Secure Fernet key management
def get_fernet() -> Fernet:
    """Return the Fernet instance used to encrypt TOTP secrets.

    Production should provide TOTP_ENC_KEY through the environment.
    Local development uses a protected key file.

    Never silently generate a replacement key if enrolled users
    already have encrypted TOTP secrets.
    """
    key = os.environ.get("TOTP_ENC_KEY")

    if key:
        return Fernet(key.encode())

    if KEY_FILE.exists():
        return Fernet(KEY_FILE.read_bytes())

    # Do not create a replacement key if existing MFA records depend
    # on a key that is now missing.
    from authentication import auth

    users = auth.load_users()
    enrolled_users = [
        username
        for username, user in users.items()
        if user.get("totp_enrolled") and user.get("totp_secret")
    ]

    if enrolled_users:
        raise RuntimeError(
            "The MFA encryption key is missing, but enrolled users "
            "have encrypted TOTP secrets. Restore the original key."
        )

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    new_key = Fernet.generate_key()

    try:
        fd = os.open(
            KEY_FILE,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
        with os.fdopen(fd, "wb") as key_file:
            key_file.write(new_key)
    except FileExistsError:
        # Another process created the key at the same time.
        new_key = KEY_FILE.read_bytes()

    return Fernet(new_key)


# v2.0.0 - Generate and provision TOTP secrets
def generate_secret() -> str:
    """Generate a new Base32 TOTP secret."""
    return pyotp.random_base32()


def provisioning_uri(secret: str, username: str) -> str:
    """Create the authenticator-app provisioning URI."""
    return pyotp.TOTP(secret).provisioning_uri(
        name=username,
        issuer_name=ISSUER,
    )


def generate_qr_code(uri: str) -> bytes:
    """Generate a PNG QR code for authenticator enrollment."""
    buffer = io.BytesIO()
    qrcode.make(uri).save(buffer, format="PNG")
    return buffer.getvalue()


# v2.0.0 - Encrypt and decrypt TOTP secrets
def encrypt_secret(secret: str) -> str:
    """Encrypt a TOTP secret before saving it to users.json."""
    return get_fernet().encrypt(secret.encode()).decode()


def decrypt_secret(encrypted_secret: str) -> str:
    """Decrypt a stored TOTP secret."""
    return get_fernet().decrypt(encrypted_secret.encode()).decode()


# v2.0.0 - TOTP verification with replay protection
def verify_code(
    secret: str,
    code: str,
    last_step: int = 0,
    now: float | None = None,
) -> int | None:
    """Return the matched TOTP time-step, or None if invalid.

    Allows one time-step of clock drift in either direction.
    Rejects a time-step that has already been used.
    """
    code = (code or "").strip().replace(" ", "")

    if not (code.isdigit() and len(code) == 6):
        return None

    totp = pyotp.TOTP(secret)
    current_time = time.time() if now is None else now

    current_step = int(current_time // totp.interval)

    for offset in (-1, 0, 1):
        expected = totp.at(
            current_time,
            counter_offset=offset,
        )

        if hmac.compare_digest(expected, code):
            matched_step = current_step + offset

            if matched_step > last_step:
                return matched_step

            return None

    return None
