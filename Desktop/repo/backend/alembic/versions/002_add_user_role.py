"""Add role column to users and set admin role

Revision ID: 002
Revises: 001
Create Date: 2026-07-10
"""
from alembic import op

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE users ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'operatore'
    """)
    op.execute("""
        UPDATE users SET role = 'admin' WHERE email = 'admin@aslsalerno.it'
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS role")
