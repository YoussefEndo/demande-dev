"""Fusionne Responsable IT dans le rôle Administrateur.

Revision ID: a1b2c3d4e5f6
Revises: e2629055360a
Create Date: 2026-12-04 10:40:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = "a1b2c3d4e5f6"
down_revision = "e2629055360a"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        sa.text("UPDATE users SET role = 'ADMIN' WHERE role = 'RESPONSABLE_IT'")
    )


def downgrade():
    raise RuntimeError(
        "La fusion des rôles est irréversible : les comptes ADMIN existants et "
        "les anciens comptes RESPONSABLE_IT ne peuvent plus être distingués."
    )
