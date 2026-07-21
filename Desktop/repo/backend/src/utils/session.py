"""Signed-cookie sessions.

The login endpoint issues a short-lived, HMAC-signed cookie; protected routes
verify it. Signing with the stdlib (``hmac``/``hashlib``) keeps this
dependency-free — the cookie is tamper-evident but not encrypted, so it only
carries the user's email and an expiry, never a secret.

The signing key comes from ``SESSION_SECRET`` (set in ``backend/.env`` for
development and as an environment variable in AWS). A weak fallback is used
when it is unset so local dev works out of the box; production must set it.
"""

import hashlib
import hmac
import logging
import os
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode

from fastapi import HTTPException, Request, status

logger = logging.getLogger(__name__)

COOKIE_NAME = "asl_session"
SESSION_TTL = 60 * 60 * 8  # 8 hours

PREAUTH_COOKIE_NAME = "asl_preauth"
PREAUTH_TTL = 60 * 5  # 5 minutes

# Secure cookies require HTTPS; disable for local http dev via SESSION_COOKIE_SECURE=0.
COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "1") != "0"

_DEV_FALLBACK_SECRET = "dev-insecure-secret-change-me"


class NotAuthenticatedError(Exception):
    """Raised on protected *pages* when no valid session is present.

    Handled by an exception handler (see ``src/api.py``) that redirects the
    browser to the login page rather than returning a JSON error.
    """


def _secret() -> bytes:
    secret = os.environ.get("SESSION_SECRET")
    if not secret:
        logger.warning(
            "SESSION_SECRET is not set; using an insecure development fallback"
        )
        secret = _DEV_FALLBACK_SECRET
    return secret.encode()


def create_session_token(email: str) -> str:
    """Return a signed ``payload.signature`` token for ``email``."""
    expiry = int(time.time()) + SESSION_TTL
    payload = f"{email}|{expiry}".encode()
    signature = hmac.new(_secret(), payload, hashlib.sha256).digest()
    return f"{urlsafe_b64encode(payload).decode()}.{urlsafe_b64encode(signature).decode()}"


def verify_session_token(token: str | None) -> str | None:
    """Return the email from a valid, unexpired token, otherwise ``None``."""
    if not token or "." not in token:
        return None

    payload_b64, _, signature_b64 = token.partition(".")
    try:
        payload = urlsafe_b64decode(payload_b64.encode())
        signature = urlsafe_b64decode(signature_b64.encode())
    except (ValueError, TypeError):
        return None

    expected = hmac.new(_secret(), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(signature, expected):
        return None

    try:
        email, expiry = payload.decode().rsplit("|", 1)
        if int(expiry) < int(time.time()):
            return None
    except ValueError:
        return None

    return email


def create_preauth_token(email: str) -> str:
    """Short-lived token issued after password check, before TOTP verification."""
    expiry = int(time.time()) + PREAUTH_TTL
    payload = f"{email}|{expiry}".encode()
    signature = hmac.new(_secret(), payload, hashlib.sha256).digest()
    return f"{urlsafe_b64encode(payload).decode()}.{urlsafe_b64encode(signature).decode()}"


def verify_preauth_token(token: str | None) -> str | None:
    """Return the email from a valid, unexpired pre-auth token, otherwise None."""
    if not token or "." not in token:
        return None
    payload_b64, _, signature_b64 = token.partition(".")
    try:
        payload = urlsafe_b64decode(payload_b64.encode())
        signature = urlsafe_b64decode(signature_b64.encode())
    except (ValueError, TypeError):
        return None
    expected = hmac.new(_secret(), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        email, expiry = payload.decode().rsplit("|", 1)
        if int(expiry) < int(time.time()):
            return None
    except ValueError:
        return None
    return email


def current_user(request: Request) -> str | None:
    """Email of the logged-in user for this request, or ``None``."""
    return verify_session_token(request.cookies.get(COOKIE_NAME))


def require_page_login(request: Request) -> str:
    """Page dependency: redirect to the login page when unauthenticated."""
    email = current_user(request)
    if email is None:
        raise NotAuthenticatedError()
    return email


def require_api_login(request: Request) -> str:
    """API dependency: return 401 (no redirect) when unauthenticated."""
    email = current_user(request)
    if email is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticazione richiesta",
        )
    return email


def require_admin(request: Request) -> str:
    """API dependency: 401 if unauthenticated, 403 if not admin."""
    from src.utils.database import get_user_role
    email = current_user(request)
    if email is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Autenticazione richiesta")
    if get_user_role(email) != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Accesso riservato agli amministratori")
    return email


def require_admin_page(request: Request) -> str:
    """Page dependency: redirect to login if unauthenticated, 403 if not admin."""
    from src.utils.database import get_user_role
    email = current_user(request)
    if email is None:
        raise NotAuthenticatedError()
    if get_user_role(email) != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Accesso riservato agli amministratori")
    return email
