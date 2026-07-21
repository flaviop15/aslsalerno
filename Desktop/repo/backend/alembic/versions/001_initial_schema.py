"""Initial schema

Revision ID: 001
Revises:
Create Date: 2026-07-10
"""
from alembic import op

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS appointments (
            "id" BIGINT,
            "patientFirstName" TEXT,
            "patientLastName" TEXT,
            "patientCode" TEXT,
            "patientPhone" TEXT,
            "patientEmail" TEXT,
            "patientSex" TEXT,
            "patientBirthDate" TEXT,
            "comuneResidenza" TEXT,
            "scheduledDate" TEXT,
            "executionUnit" TEXT,
            "productDescription" TEXT,
            "bookingStatus" TEXT,
            "payed" TEXT,
            "prescriptionAmount" TEXT,
            "exemptionCode" TEXT,
            "attendingDoctor" TEXT,
            "noteCup" TEXT,
            "telefono" TEXT,
            "visitOutcomeAsl" TEXT,
            "visitOutcomeCup" TEXT,
            "no_show" REAL,
            "shown" BOOLEAN,
            "contacted" BOOLEAN,
            "notes" TEXT,
            "outcome" TEXT,
            "outcome_reason" TEXT,
            "postazione" TEXT,
            "alternativePhone" TEXT,
            "alternativePhoneRef" TEXT,
            "annotazioni" TEXT,
            PRIMARY KEY ("id", "scheduledDate")
        )
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id SERIAL PRIMARY KEY,
            ts TEXT NOT NULL,
            operator TEXT NOT NULL,
            appointment_id BIGINT NOT NULL,
            scheduled_date TEXT NOT NULL,
            changes TEXT NOT NULL
        )
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'operatore'
        )
    """)


def downgrade() -> None:
    pass
