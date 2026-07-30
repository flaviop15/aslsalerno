"""Add indirizzoResidenza to appointments

L'indirizzo di residenza finiva dentro ``postazione``, che è invece un campo
dell'operatore: ora ha una colonna propria e ``postazione`` nasce vuota.

Revision ID: 003
Revises: 002
Create Date: 2026-07-30
"""
from alembic import op

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE appointments ADD COLUMN IF NOT EXISTS "indirizzoResidenza" TEXT
    """)
    # postazione conteneva l'indirizzo di residenza: lo si travasa tale e quale.
    # postazione NON viene svuotata: su una riga già toccata da un operatore non
    # è distinguibile dal valore seminato dall'import, e cancellarla perderebbe
    # un dato inserito a mano.
    op.execute("""
        UPDATE appointments
        SET "indirizzoResidenza" = "postazione"
        WHERE "postazione" IS NOT NULL
          AND "indirizzoResidenza" IS NULL
    """)


def downgrade() -> None:
    op.execute('ALTER TABLE appointments DROP COLUMN IF EXISTS "indirizzoResidenza"')
