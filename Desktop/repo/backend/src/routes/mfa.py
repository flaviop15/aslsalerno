"""MFA routes: email OTP verification."""

import logging

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from src.config import TEMPLATES_DIR
from src.utils.email_otp import verify_otp
from src.utils.session import (
    COOKIE_NAME,
    COOKIE_SECURE,
    PREAUTH_COOKIE_NAME,
    SESSION_TTL,
    create_session_token,
    verify_preauth_token,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["mfa"])
templates = Jinja2Templates(directory=TEMPLATES_DIR)


def _issue_session(response: Response, email: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=create_session_token(email),
        max_age=SESSION_TTL,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
    )
    response.delete_cookie(key=PREAUTH_COOKIE_NAME, httponly=True, samesite="lax")


class MFACodeRequest(BaseModel):
    code: str


@router.get("/mfa/verify", response_class=HTMLResponse)
def mfa_verify_page(request: Request) -> HTMLResponse:
    email = verify_preauth_token(request.cookies.get(PREAUTH_COOKIE_NAME))
    if not email:
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(request, "mfa_verify.html", {})


@router.post("/mfa/verify")
def mfa_verify(req: MFACodeRequest, request: Request, response: Response) -> dict:
    email = verify_preauth_token(request.cookies.get(PREAUTH_COOKIE_NAME))
    if not email:
        return {"ok": False, "detail": "Sessione scaduta, effettua nuovamente il login"}

    if not verify_otp(email, req.code):
        return {"ok": False, "detail": "Codice non valido o scaduto"}

    _issue_session(response, email)
    logger.info("Email OTP verified for %s", email)
    return {"ok": True, "redirect": "/navigation"}
