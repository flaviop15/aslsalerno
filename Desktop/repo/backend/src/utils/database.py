"""PostgreSQL persistence for the appointments synced from SORESA."""

import json
import os
from datetime import date, datetime, timedelta, timezone

import bcrypt

from src.utils.db import connect, dict_row

# Past appointments older than this are archived/read-only — must match the
# frontend's PAST_FREEZE_DAYS in navigation.js, this is the server-side guarantee.
FREEZE_DAYS = 5


class FrozenRecordError(Exception):
    """Raised when attempting to modify an appointment past the freeze window."""


class ValidationError(Exception):
    """Raised when a record update fails a business-rule check."""

SCHEMA: dict[str, str] = {
    "id": "BIGINT",
    "patientFirstName": "TEXT",
    "patientLastName": "TEXT",
    "patientCode": "TEXT",
    "patientPhone": "TEXT",
    "patientEmail": "TEXT",
    "patientSex": "TEXT",
    "patientBirthDate": "TEXT",
    "comuneResidenza": "TEXT",
    "indirizzoResidenza": "TEXT",
    "scheduledDate": "TEXT",
    "executionUnit": "TEXT",
    "productDescription": "TEXT",
    "bookingStatus": "TEXT",
    "payed": "TEXT",
    "prescriptionAmount": "TEXT",
    "exemptionCode": "TEXT",
    "attendingDoctor": "TEXT",
    "noteCup": "TEXT",
    "telefono": "TEXT",
    "visitOutcomeAsl": "TEXT",
    "visitOutcomeCup": "TEXT",
    "no_show": "REAL",
    # User-editable fields — never overwritten by a re-upload.
    "shown": "BOOLEAN",
    "contacted": "BOOLEAN",
    "notes": "TEXT",
    "outcome": "TEXT",
    "outcome_reason": "TEXT",
    "postazione": "TEXT",
    "alternativePhone": "TEXT",
    "alternativePhoneRef": "TEXT",
    "annotazioni": "TEXT",
}

TABLE = "appointments"
AUDIT_TABLE = "audit_log"
KEY_COLUMNS = ("id", "scheduledDate")
EDITABLE_COLUMNS = (
    "contacted",
    "shown",
    "notes",
    "outcome",
    "outcome_reason",
    "patientPhone",
    "patientEmail",
    "attendingDoctor",
    "postazione",
    "alternativePhone",
    "alternativePhoneRef",
    "telefono",
    "visitOutcomeAsl",
    "annotazioni",
)

_TRUTHY = (True, 1, "true", "True")


def _to_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value).date()
        except ValueError:
            return None
    return None


_PAYED_VALUES = {"pagato", "non_pagato", "pagato_senza_ricevuta", "da_verificare"}

def _serialize(record: dict, column: str):
    value = record.get(column)
    if column == "contacted":
        return value in _TRUTHY
    if column == "shown":
        if value is None:
            scheduled = _to_date(record.get("scheduledDate"))
            return scheduled is not None and scheduled < date.today()
        return value in _TRUTHY
    if isinstance(value, date):
        return value.isoformat()
    if SCHEMA[column] == "TEXT" and value is not None and not isinstance(value, str):
        return str(value)
    return value


def _is_frozen(scheduled_date) -> bool:
    scheduled = _to_date(scheduled_date)
    if scheduled is None:
        return False
    return scheduled < date.today() - timedelta(days=FREEZE_DAYS)


def _table_exists(conn, table: str) -> bool:
    row = conn.execute("SELECT to_regclass(%s)", (table,)).fetchone()
    return row is not None and row[0] is not None


# ---------- audit log ----------

def _ensure_audit_table(conn) -> None:
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {AUDIT_TABLE} (
            id SERIAL PRIMARY KEY,
            ts TEXT NOT NULL,
            operator TEXT NOT NULL,
            appointment_id BIGINT NOT NULL,
            scheduled_date TEXT NOT NULL,
            changes TEXT NOT NULL
        )
        """
    )


def _log_audit(conn, operator: str, appointment_id: int, scheduled_date: str, changes: dict) -> None:
    _ensure_audit_table(conn)
    conn.execute(
        f"INSERT INTO {AUDIT_TABLE} (ts, operator, appointment_id, scheduled_date, changes) "
        "VALUES (%s, %s, %s, %s, %s)",
        (
            datetime.now(timezone.utc).isoformat(),
            operator,
            appointment_id,
            scheduled_date,
            json.dumps(changes, default=str),
        ),
    )


def read_audit_log(appointment_id: int | None = None) -> list[dict]:
    with connect(readonly=True) as conn:
        if not _table_exists(conn, AUDIT_TABLE):
            return []
        query = f"SELECT * FROM {AUDIT_TABLE}"
        params: tuple = ()
        if appointment_id is not None:
            query += " WHERE appointment_id = %s"
            params = (appointment_id,)
        query += " ORDER BY id DESC LIMIT 500"
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(query, params)
            return cur.fetchall()


# ---------- appointments ----------

def save_appointments(records: list[dict]) -> int:
    """Upsert records into the appointments table.

    On conflict (same id + scheduledDate), all columns are refreshed EXCEPT
    the user-editable ones (contacted, shown, notes, outcome, outcome_reason),
    which are preserved so a re-upload doesn't erase operator data.
    """
    columns = list(SCHEMA)
    cols_ddl = ", ".join(f'"{name}" {type_}' for name, type_ in SCHEMA.items())
    key_ddl = ", ".join(f'"{c}"' for c in KEY_COLUMNS)
    placeholders = ", ".join("%s" for _ in columns)
    insert_cols = ", ".join(f'"{c}"' for c in columns)
    # EDITABLE_COLUMNS are protected from re-upload overwrites.
    # Exception: postazione uses COALESCE so Excel fills it when the DB value is NULL,
    # but a value the user manually set is never overwritten.
    fill_if_null = {"postazione"}
    update_clause = ", ".join(
        f'"{c}" = COALESCE({TABLE}."{c}", excluded."{c}")'
        if c in fill_if_null else
        f'"{c}" = excluded."{c}"'
        for c in columns
        if c not in KEY_COLUMNS and c not in EDITABLE_COLUMNS or c in fill_if_null
    )

    with connect() as conn:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {TABLE} ({cols_ddl}, PRIMARY KEY ({key_ddl}))"
        )
        for col_name, col_type in SCHEMA.items():
            conn.execute(
                f'ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS "{col_name}" {col_type}'
            )
        with conn.cursor() as cur:
            cur.executemany(
                f"INSERT INTO {TABLE} ({insert_cols}) VALUES ({placeholders}) "
                f"ON CONFLICT ({key_ddl}) DO UPDATE SET {update_clause}",
                [tuple(_serialize(r, c) for c in columns) for r in records],
            )

    return len(records)


def update_statuses(updates: list[dict], operator: str = "system") -> int:
    """Persist the contacted/shown flags (batch save from the toolbar)."""
    if not updates:
        return 0

    updates = [u for u in updates if not _is_frozen(u["scheduledDate"])]
    if not updates:
        return 0

    with connect() as conn:
        if not _table_exists(conn, TABLE):
            return 0
        with conn.cursor() as cur:
            cur.executemany(
                f'UPDATE {TABLE} SET "contacted" = %s, "shown" = %s '
                f'WHERE "id" = %s AND "scheduledDate" = %s',
                [
                    (
                        u.get("contacted") in _TRUTHY,
                        u.get("shown") in _TRUTHY,
                        u["id"],
                        u["scheduledDate"],
                    )
                    for u in updates
                ],
            )
            count = cur.rowcount

        if count > 0 and operator != "system":
            for u in updates:
                _log_audit(
                    conn,
                    operator,
                    u["id"],
                    u["scheduledDate"],
                    {"contacted": u.get("contacted"), "shown": u.get("shown")},
                )

    return count


def update_record(record: dict, operator: str) -> bool:
    """Persist all editable fields for a single appointment (detail modal save)."""
    if _is_frozen(record["scheduledDate"]):
        raise FrozenRecordError(
            f"Appointment {record['id']} on {record['scheduledDate']} is archived "
            f"(older than {FREEZE_DAYS} days) and cannot be modified"
        )

    outcome = record.get("outcome")
    outcome_reason = record.get("outcome_reason") if outcome == "non_erogato" else None
    if outcome == "non_erogato" and not outcome_reason:
        raise ValidationError("outcome_reason is required when outcome is non_erogato")

    with connect() as conn:
        if not _table_exists(conn, TABLE):
            return False

        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f'SELECT * FROM {TABLE} WHERE "id" = %s AND "scheduledDate" = %s',
                (record["id"], record["scheduledDate"]),
            )
            old_row: dict = cur.fetchone() or {}

        shown = record.get("shown")
        if outcome == "erogato":
            shown = True
        elif outcome == "non_erogato":
            shown = False

        note_to_archive = record.get("notes")  # captured for audit; cleared from record after save

        fields = {
            "contacted": record.get("contacted", False) in _TRUTHY or record.get("contacted") is True,
            "shown": shown,
            "notes": None,   # always clear after archiving to history
            "outcome": outcome,
            "outcome_reason": outcome_reason,
            # Patient fields
            "patientFirstName": record.get("patientFirstName"),
            "patientLastName":  record.get("patientLastName"),
            "patientCode":      record.get("patientCode"),
            "patientBirthDate": record.get("patientBirthDate"),
            "patientSex":       record.get("patientSex"),
            "patientPhone":     record.get("patientPhone"),
            "patientEmail":     record.get("patientEmail"),
            # Appointment fields
            "productDescription": record.get("productDescription"),
            "executionUnit":      record.get("executionUnit"),
            "attendingDoctor":    record.get("attendingDoctor"),
            "exemptionCode":      record.get("exemptionCode"),
            "bookingStatus":      record.get("bookingStatus"),
            "payed":              record.get("payed") if record.get("payed") in _PAYED_VALUES else None,
            "prescriptionAmount": record.get("prescriptionAmount"),
            "no_show":            record.get("no_show"),
            # Contact fields
            "postazione":         record.get("postazione"),
            "alternativePhone":   record.get("alternativePhone"),
            "alternativePhoneRef": record.get("alternativePhoneRef"),
            # Visit outcome / annotations / extra phone
            "telefono":        record.get("telefono"),
            "visitOutcomeAsl": record.get("visitOutcomeAsl"),
            "annotazioni":     record.get("annotazioni"),
        }

        set_clause = ", ".join(f'"{k}" = %s' for k in fields)
        params = list(fields.values()) + [record["id"], record["scheduledDate"]]

        with conn.cursor() as cur:
            cur.execute(
                f'UPDATE {TABLE} SET {set_clause} WHERE "id" = %s AND "scheduledDate" = %s',
                params,
            )
            modified = cur.rowcount > 0

        _AUDITABLE = {"contacted", "notes", "no_show", "payed", "alternativePhone", "alternativePhoneRef"}
        if modified:
            # For notes, compare old DB value vs what was just submitted (not the NULL we wrote)
            audit_vals = {**fields, "notes": note_to_archive}
            diff = {
                k: {"old": old_row.get(k), "new": v}
                for k, v in audit_vals.items()
                if k in _AUDITABLE and not _audit_vals_equal(old_row.get(k), v)
            }
            if diff:
                _log_audit(conn, operator, record["id"], record["scheduledDate"], diff)

    return modified


def migrate_appointments_table() -> None:
    """Add missing columns and fix wrong column types in the live appointments table."""
    try:
        with connect() as conn:
            if not _table_exists(conn, TABLE):
                return
            for col_name, col_type in SCHEMA.items():
                conn.execute(
                    f'ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS "{col_name}" {col_type}'
                )
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT column_name, udt_name FROM information_schema.columns "
                    "WHERE table_name = %s AND table_schema = 'public'",
                    (TABLE,),
                )
                live_types = {row[0]: row[1] for row in cur.fetchall()}
            for col_name, col_type in SCHEMA.items():
                live = live_types.get(col_name)
                if col_name == "payed" and live in ("bool",):
                    _log.info("Migrating payed: BOOLEAN → TEXT with value mapping")
                    conn.execute(
                        f'ALTER TABLE {TABLE} ALTER COLUMN "payed" TYPE TEXT '
                        f'USING CASE WHEN "payed" = true THEN \'pagato\' '
                        f'WHEN "payed" = false THEN \'non_pagato\' ELSE NULL END'
                    )
                elif col_type == "TEXT" and live not in ("text", None):
                    _log.info("Fixing column type %s: %s → TEXT", col_name, live)
                    conn.execute(
                        f'ALTER TABLE {TABLE} ALTER COLUMN "{col_name}" TYPE TEXT '
                        f'USING "{col_name}"::TEXT'
                    )
                elif col_type == "BIGINT" and live == "int4":
                    _log.info("Fixing column type %s: int4 → BIGINT", col_name)
                    conn.execute(
                        f'ALTER TABLE {TABLE} ALTER COLUMN "{col_name}" TYPE BIGINT '
                        f'USING "{col_name}"::BIGINT'
                    )
    except Exception as exc:
        _log.warning("migrate_appointments_table failed: %s", exc)


def _audit_vals_equal(a, b) -> bool:
    if a == b:
        return True
    if a in (None, "") and b in (None, ""):
        return True
    try:
        if abs(float(a) - float(b)) < 0.01:
            return True
    except (TypeError, ValueError):
        pass
    return False


def read_appointments(past_only: bool = False, upcoming_only: bool = False) -> list[dict]:
    query = f"SELECT * FROM {TABLE}"
    params: tuple = ()
    if past_only:
        query += ' WHERE "scheduledDate" < %s'
        params = (date.today().isoformat(),)
    elif upcoming_only:
        query += ' WHERE "scheduledDate" >= %s'
        params = (date.today().isoformat(),)

    with connect(readonly=True) as conn:
        if not _table_exists(conn, TABLE):
            return []
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(query, params)
            return cur.fetchall()


# ---------- users ----------

USERS_TABLE = "users"

# Utenza amministrativa iniziale. La password NON ha un valore di default: se
# ADMIN_PASSWORD non è configurata il seeding viene saltato, perché una password
# scritta nel codice è una password nota a chiunque legga il repository.
_ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@aslsalerno.it")
_ADMIN_NAME = os.environ.get("ADMIN_NAME", "Amministratore")


import logging as _logging
_log = _logging.getLogger(__name__)


def seed_users() -> None:
    """Ensure the users table exists and the admin account is present."""
    try:
        with connect() as conn:
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {USERS_TABLE} (
                    id SERIAL PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'operatore'
                )
                """
            )
            conn.execute(
                f"ALTER TABLE {USERS_TABLE} ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'operatore'"
            )
            conn.execute(
                f"ALTER TABLE {USERS_TABLE} ADD COLUMN IF NOT EXISTS totp_secret TEXT"
            )

            password = os.environ.get("ADMIN_PASSWORD")
            if not password:
                _log.warning(
                    "ADMIN_PASSWORD non configurata: l'utenza amministrativa non "
                    "viene creata. Impostarla e riavviare per abilitare l'accesso."
                )
                return

            hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
            conn.execute(
                f"""
                INSERT INTO {USERS_TABLE} (email, password_hash, full_name, role)
                VALUES (%s, %s, %s, 'admin')
                ON CONFLICT (email) DO UPDATE SET role = 'admin'
                """,
                (_ADMIN_EMAIL, hashed, _ADMIN_NAME),
            )
    except Exception as exc:
        _log.warning("seed_users failed (DB may be unavailable): %s", exc)


def get_user_role(email: str) -> str | None:
    """Return the role for the given email, or None if not found."""
    try:
        with connect(readonly=True) as conn:
            row = conn.execute(
                f"SELECT role FROM {USERS_TABLE} WHERE email = %s",
                (email.strip().lower(),),
            ).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def list_users() -> list[dict]:
    with connect(readonly=True) as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(f'SELECT id, email, full_name, role FROM {USERS_TABLE} ORDER BY id')
            return cur.fetchall()


def create_user(email: str, password: str, full_name: str, role: str = "operatore") -> None:
    """Insert a new user. Raises ValueError on duplicate email."""
    import psycopg
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    try:
        with connect() as conn:
            conn.execute(
                f"INSERT INTO {USERS_TABLE} (email, password_hash, full_name, role) VALUES (%s, %s, %s, %s)",
                (email.strip().lower(), hashed, full_name, role),
            )
    except psycopg.errors.UniqueViolation:
        raise ValueError(f"Email già registrata: {email}")


def delete_user(user_id: int) -> bool:
    """Delete a user by id. Returns True if a row was deleted."""
    with connect() as conn:
        result = conn.execute(
            f"DELETE FROM {USERS_TABLE} WHERE id = %s AND email != %s",
            (user_id, _ADMIN_EMAIL),
        )
        return result.rowcount > 0


def get_totp_secret(email: str) -> str | None:
    try:
        with connect(readonly=True) as conn:
            row = conn.execute(
                f"SELECT totp_secret FROM {USERS_TABLE} WHERE email = %s",
                (email.strip().lower(),),
            ).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def save_totp_secret(email: str, secret: str) -> None:
    with connect() as conn:
        conn.execute(
            f"UPDATE {USERS_TABLE} SET totp_secret = %s WHERE email = %s",
            (secret, email.strip().lower()),
        )


def change_password(email: str, old_password: str, new_password: str) -> bool:
    """Verify old_password and replace with new_password. Returns False if old password is wrong."""
    with connect(readonly=True) as conn:
        row = conn.execute(
            f"SELECT password_hash FROM {USERS_TABLE} WHERE email = %s",
            (email.strip().lower(),),
        ).fetchone()
    if row is None or not bcrypt.checkpw(old_password.encode(), row[0].encode()):
        return False
    new_hash = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
    with connect() as conn:
        conn.execute(
            f"UPDATE {USERS_TABLE} SET password_hash = %s WHERE email = %s",
            (new_hash, email.strip().lower()),
        )
    return True
