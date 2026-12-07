"""fusion des roles Responsable IT et Administrateur

Revision ID: c4e8f2a1b6d9
Revises: d90f531bde5e
Create Date: 2026-10-29 09:45:00.000000

Cette révision est conservée pour la compatibilité de l'historique Alembic,
mais elle ne fait plus rien : les rôles RESPONSABLE_IT et ADMIN sont à nouveau
distincts et ne doivent pas être fusionnés.

"""

revision = "c4e8f2a1b6d9"
down_revision = "d90f531bde5e"
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass