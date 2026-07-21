"""Email-based OTP: generate, send, and verify one-time codes."""

import logging
import os
import random
import smtplib
import threading
import time
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_store: dict[str, tuple[str, float]] = {}  # email -> (code, expiry)
_OTP_TTL = 600  # 10 minutes


def send_otp(email: str) -> None:
    code = f"{random.SystemRandom().randint(0, 999999):06d}"
    expiry = time.monotonic() + _OTP_TTL

    with _lock:
        _store[email] = (code, expiry)

    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ["SMTP_USER"]
    password = os.environ["SMTP_PASSWORD"]
    sender = os.environ.get("SMTP_FROM", user)

    msg = MIMEText(
        f"Il tuo codice di accesso per ASL Salerno è:\n\n"
        f"    {code}\n\n"
        f"Il codice è valido per 10 minuti.",
        "plain",
        "utf-8",
    )
    msg["Subject"] = "Codice di accesso ASL Salerno"
    msg["From"] = sender
    msg["To"] = email

    with smtplib.SMTP(host, port) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.login(user, password)
        smtp.sendmail(sender, [email], msg.as_string())

    logger.info("OTP sent to %s", email)


def verify_otp(email: str, code: str) -> bool:
    with _lock:
        entry = _store.get(email)
        if not entry:
            return False
        stored_code, expiry = entry
        if time.monotonic() > expiry:
            _store.pop(email, None)
            return False
        if stored_code != code.strip():
            return False
        _store.pop(email, None)
        return True
