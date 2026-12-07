"""identité et autorisations issues d'Active Directory

Revision ID: f7a1c2d3e4b5
Revises: c4e8f2a1b6d9
Create Date: 2026-11-02 12:00:00.000000

"""
import sqlalchemy as sa
from alembic import op


revision = "f7a1c2d3e4b5"
down_revision = "c4e8f2a1b6d9"
branch_labels = None
depends_on = None


def upgrade():
    connexion = op.get_bind()
    colonnes = {
        colonne["name"] for colonne in sa.inspect(connexion).get_columns("users")
    }

    if "auth_source" not in colonnes:
        op.add_column(
            "users",
            sa.Column(
                "auth_source",
                sa.String(length=20),
                nullable=False,
                server_default="LOCAL",
            ),
        )
    if "ad_dn" not in colonnes:
        op.add_column("users", sa.Column("ad_dn", sa.String(length=512), nullable=True))
    if "ad_sam_account_name" not in colonnes:
        op.add_column(
            "users",
            sa.Column("ad_sam_account_name", sa.String(length=100), nullable=True),
        )
    if "ad_object_sid" not in colonnes:
        op.add_column(
            "users", sa.Column("ad_object_sid", sa.String(length=255), nullable=True)
        )
    if "ad_last_synced_at" not in colonnes:
        op.add_column(
            "users", sa.Column("ad_last_synced_at", sa.DateTime(), nullable=True)
        )

    index_names = {
        index["name"] for index in sa.inspect(connexion).get_indexes("users")
    }
    if "ix_users_auth_source" not in index_names:
        op.create_index("ix_users_auth_source", "users", ["auth_source"])
    if "ix_users_ad_dn" not in index_names:
        op.create_index("ix_users_ad_dn", "users", ["ad_dn"], unique=True)
    if "ix_users_ad_sam_account_name" not in index_names:
        op.create_index(
            "ix_users_ad_sam_account_name",
            "users",
            ["ad_sam_account_name"],
            unique=True,
        )


def downgrade():
    op.drop_index("ix_users_ad_sam_account_name", table_name="users")
    op.drop_index("ix_users_ad_dn", table_name="users")
    op.drop_index("ix_users_auth_source", table_name="users")
    op.drop_column("users", "ad_last_synced_at")
    op.drop_column("users", "ad_object_sid")
    op.drop_column("users", "ad_sam_account_name")
    op.drop_column("users", "ad_dn")
    op.drop_column("users", "auth_source")
