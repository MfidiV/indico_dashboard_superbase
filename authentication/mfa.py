
"""MFA helpers for the Indico Dashboard.

Version 2.2.0
- TOTP secret generation and verification.
- QR-code provisioning.
- Fernet encryption of secrets at rest.
- TOTP replay protection.
"""

import hmac
import io
import os
import time

import pyotp
import qrcode
from cryptography.fernet import Fernet


# v2.0.0 - MFA configuration
ISSUER = "CHPC Events Dashboard"


# v2.0.0 - Secure Fernet key management
def _configured_key() -> str | None:
    """Find the Fernet key in the environment or Streamlit secrets."""
    key = os.environ.get("TOTP_ENC_KEY")
    if key:
        return key

    try:
        import streamlit as st

        return st.secrets["security"]["totp_enc_key"]
    except Exception:
        return None


def get_fernet() -> Fernet:
    """Return the Fernet instance used to encrypt TOTP secrets.

    The key lives outside the database (environment variable
    TOTP_ENC_KEY or ``[security] totp_enc_key`` in secrets.toml) so a
    database leak alone cannot expose TOTP secrets. A key is never
    generated automatically: a new key would make every enrolled
    user's stored secret undecryptable.
    """
    key = _configured_key()

    if not key:
        raise RuntimeError(
            "MFA encryption key is not configured. Set TOTP_ENC_KEY or "
            "[security] totp_enc_key in .streamlit/secrets.toml. For an "
            "existing deployment, reuse the key from data/.totp.key. "
            "For a brand-new deployment generate one with: python -c "
            "\"from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())\""
        )

    return Fernet(key.encode() if isinstance(key, str) else key)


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
    """Encrypt a TOTP secret before saving it to the database."""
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
