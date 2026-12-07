"""suppression assistant et cahiers

Revision ID: e2629055360a
Revises: f7a1c2d3e4b5
Create Date: 2026-11-30 12:37:53.765737

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e2629055360a'
down_revision = 'f7a1c2d3e4b5'
branch_labels = None
depends_on = None


def upgrade():
    # Drop child tables before their parents so PostgreSQL foreign keys
    # never block the migration.
    op.drop_table('cahier_versions')
    op.drop_table('cahier_sections')
    op.drop_table('cahiers_charges')
    op.drop_table('besoin_resumes')
    op.drop_table('chat_messages')
    op.drop_table('chat_conversations')


def downgrade():
    op.create_table('chat_conversations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('titre', sa.String(length=150), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('demande_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['demande_id'], ['development_requests.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('chat_conversations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_chat_conversations_user_id'), ['user_id'], unique=False)

    op.create_table('chat_messages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('conversation_id', sa.Integer(), nullable=False),
    sa.Column('role', sa.String(length=20), nullable=False),
    sa.Column('contenu', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['conversation_id'], ['chat_conversations.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('chat_messages', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_chat_messages_conversation_id'), ['conversation_id'], unique=False)

    op.create_table('besoin_resumes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('conversation_id', sa.Integer(), nullable=False),
    sa.Column('demande_id', sa.Integer(), nullable=True),
    sa.Column('contenu', sa.Text(), nullable=False),
    sa.Column('statut', sa.String(length=20), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.Column('confirmed_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['conversation_id'], ['chat_conversations.id'], ),
    sa.ForeignKeyConstraint(['demande_id'], ['development_requests.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('conversation_id')
    )

    op.create_table('cahiers_charges',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('demande_id', sa.Integer(), nullable=False),
    sa.Column('resume_id', sa.Integer(), nullable=False),
    sa.Column('auteur_id', sa.Integer(), nullable=False),
    sa.Column('statut', sa.String(length=20), nullable=False),
    sa.Column('numero_version', sa.Integer(), nullable=False),
    sa.Column('confirme_par_id', sa.Integer(), nullable=True),
    sa.Column('confirmed_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['auteur_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['confirme_par_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['demande_id'], ['development_requests.id'], ),
    sa.ForeignKeyConstraint(['resume_id'], ['besoin_resumes.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('demande_id')
    )

    op.create_table('cahier_sections',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('cahier_id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=40), nullable=False),
    sa.Column('titre', sa.String(length=150), nullable=False),
    sa.Column('contenu', sa.Text(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['cahier_id'], ['cahiers_charges.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('cahier_id', 'code')
    )
    with op.batch_alter_table('cahier_sections', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_cahier_sections_cahier_id'), ['cahier_id'], unique=False)

    op.create_table('cahier_versions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('cahier_id', sa.Integer(), nullable=False),
    sa.Column('numero', sa.Integer(), nullable=False),
    sa.Column('contenu', sa.Text(), nullable=False),
    sa.Column('auteur_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['auteur_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['cahier_id'], ['cahiers_charges.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('cahier_versions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_cahier_versions_cahier_id'), ['cahier_id'], unique=False)
