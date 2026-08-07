from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from app.config import env

SESSION_COOKIE = "adintel_session"
SESSION_MAX_AGE_SECONDS = 12 * 60 * 60
PASSWORD_HASH_ALGORITHM = "scrypt_sha256"
SCRYPT_N = 32768
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_MAXMEM = 128 * 1024 * 1024


class AuthConfigurationError(RuntimeError):
    pass


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
        maxmem=SCRYPT_MAXMEM,
    )
    return "$".join(
        [
            PASSWORD_HASH_ALGORITHM,
            str(SCRYPT_N),
            str(SCRYPT_R),
            str(SCRYPT_P),
            _b64(salt),
            _b64(digest),
        ]
    )


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, n, r, p, salt, expected = password_hash.split("$", 5)
        expected_bytes = _unb64(expected)
        if algorithm != PASSWORD_HASH_ALGORITHM:
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=_unb64(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected_bytes),
            maxmem=SCRYPT_MAXMEM,
        )
        return hmac.compare_digest(_b64(digest), expected)
    except (TypeError, ValueError, OSError):
        return False


def authenticate(email: str, password: str) -> bool:
    configured_email = admin_email()
    password_hash = admin_password_hash()
    if not configured_email or not password_hash:
        return False
    return hmac.compare_digest(email.strip().casefold(), configured_email.casefold()) and verify_password(
        password,
        password_hash,
    )


def create_session_cookie(email: str, *, now: int | None = None) -> str:
    issued_at = int(now or time.time())
    payload = {"email": email, "iat": issued_at}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    return f"{body}.{_sign(body)}"


def read_session_cookie(value: str | None, *, now: int | None = None) -> str | None:
    if not value or "." not in value:
        return None
    body, signature = value.rsplit(".", 1)
    if not hmac.compare_digest(_sign(body), signature):
        return None
    try:
        payload = json.loads(_unb64(body))
    except (json.JSONDecodeError, ValueError):
        return None
    email = str(payload.get("email") or "")
    issued_at = int(payload.get("iat") or 0)
    current_time = int(now or time.time())
    if not email or current_time - issued_at > SESSION_MAX_AGE_SECONDS:
        return None
    if not hmac.compare_digest(email.casefold(), admin_email().casefold()):
        return None
    return email


def require_auth_configured() -> None:
    missing = [
        name
        for name, value in {
            "ADINTEL_ADMIN_EMAIL": admin_email(),
            "ADINTEL_ADMIN_PASSWORD_HASH": admin_password_hash(),
            "ADINTEL_SESSION_SECRET": session_secret(),
        }.items()
        if not value
    ]
    if missing:
        raise AuthConfigurationError(
            "Missing authentication configuration: "
            + ", ".join(missing)
            + ". Edit .env before starting the operator console."
        )


def admin_email() -> str:
    return (env("ADINTEL_ADMIN_EMAIL") or "").strip()


def admin_password_hash() -> str:
    return (env("ADINTEL_ADMIN_PASSWORD_HASH") or "").strip()


def session_secret() -> str:
    return (env("ADINTEL_SESSION_SECRET") or "").strip()


def _sign(value: str) -> str:
    secret = session_secret()
    if not secret:
        return ""
    digest = hmac.new(secret.encode("utf-8"), value.encode("utf-8"), hashlib.sha256).digest()
    return _b64(digest)


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))
