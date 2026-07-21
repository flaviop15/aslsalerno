"""Authentication endpoints."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel

from src.utils.auth import verify_credentials
from src.utils.database import change_password, get_user_role
from src.utils.email_otp import send_otp
from src.utils.rate_limit import is_blocked, record_failure, record_success
from src.utils.session import (
    COOKIE_NAME,
    COOKIE_SECURE,
    PREAUTH_COOKIE_NAME,
    PREAUTH_TTL,
    SESSION_TTL,
    create_preauth_token,
    create_session_token,
    require_api_login,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["auth"])


def _client_ip(request: Request) -> str:
    """Return the real client IP, preferring X-Forwarded-For set by nginx."""
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class LoginRequest(BaseModel):
    email: str
    password: str


class LoginResponse(BaseModel):
    ok: bool
    redirect: str


@router.post("/login")
def login(
    request: LoginRequest,
    response: Response,
    http_request: Request,
) -> LoginResponse:
    """Check the email/password and, on success, issue a session cookie."""
    ip = _client_ip(http_request)

    if is_blocked(ip):
        logger.warning("Blocked login attempt from blacklisted IP %s", ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Troppi tentativi falliti. Riprova tra 15 minuti.",
        )

    email = request.email.strip().lower()
    if not verify_credentials(request.email, request.password):
        failures = record_failure(ip)
        logger.warning("Failed login attempt for %s from %s (failure %d)", email, ip, failures)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email o password non validi",
        )

    record_success(ip)

    # Admin bypasses MFA — issue a full session immediately.
    if get_user_role(email) == "admin":
        response.set_cookie(
            key=COOKIE_NAME,
            value=create_session_token(email),
            max_age=SESSION_TTL,
            httponly=True,
            secure=COOKIE_SECURE,
            samesite="lax",
        )
        logger.info("Admin login for %s from %s", email, ip)
        return LoginResponse(ok=True, redirect="/navigation")

    # Regular users — send OTP and hand off to email verification.
    try:
        send_otp(email)
    except Exception:
        logger.exception("Failed to send OTP to %s", email)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Impossibile inviare il codice via email. Contatta l'amministratore.",
        )

    response.set_cookie(
        key=PREAUTH_COOKIE_NAME,
        value=create_preauth_token(email),
        max_age=PREAUTH_TTL,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
    )
    logger.info("OTP sent for %s from %s", email, ip)
    return LoginResponse(ok=True, redirect="/mfa/verify")


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


@router.post("/change-password")
def change_password_endpoint(
    req: ChangePasswordRequest,
    user: str = Depends(require_api_login),
) -> dict:
    if len(req.new_password) < 8:
        raise HTTPException(status_code=400, detail="La nuova password deve contenere almeno 8 caratteri")
    if not change_password(user, req.old_password, req.new_password):
        raise HTTPException(status_code=401, detail="Password attuale non corretta")
    return {"ok": True}


@router.get("/logout")
def logout():
    """Clear the session cookie and redirect to the login page."""
    from fastapi.responses import RedirectResponse
    resp = RedirectResponse(url="/", status_code=303)
    resp.delete_cookie(key=COOKIE_NAME, httponly=True, samesite="lax")
    return resp
