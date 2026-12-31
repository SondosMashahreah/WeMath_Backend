"""Deduplicate editor creates without rewriting existing materials."""
from alembic import op
import sqlalchemy as sa

revision = 'wm_draft_key_20261231'
down_revision = 'wm_db_integrity_20261229'
branch_labels = depends_on = None


def upgrade():
    op.add_column('cms_content', sa.Column('create_key', sa.String(36), nullable=True))
    op.create_index('uq_cms_author_create_key', 'cms_content', ['author_id', 'create_key'],
                    unique=True, postgresql_where=sa.text('create_key IS NOT NULL'))


def downgrade():
    op.drop_index('uq_cms_author_create_key', table_name='cms_content')
    op.drop_column('cms_content', 'create_key')
