"""Credential lookup against the users table (PostgreSQL) with bcrypt hashing."""

import bcrypt
import psycopg

from src.utils.db import connect

TABLE = "users"


def verify_credentials(email: str, password: str) -> bool:
    """Return True if the email/password pair matches a stored bcrypt hash."""
    try:
        with connect(readonly=True) as conn:
            row = conn.execute(
                f"SELECT password_hash FROM {TABLE} WHERE email = %s",
                (email.strip().lower(),),
            ).fetchone()
    except psycopg.Error:
        return False

    if row is None:
        return False
    return bcrypt.checkpw(password.encode(), row[0].encode())
