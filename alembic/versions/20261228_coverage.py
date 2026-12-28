"""One responsible student workspace per lesson and resource type."""
import sqlalchemy as sa
from alembic import op

revision = 'wemath_coverage_20261228'
down_revision = 'wemath_community_20261228'
branch_labels = depends_on = None


def upgrade():
    op.create_table('cms_coverage_assignments',
        sa.Column('lesson', sa.Text, sa.ForeignKey('wemath_curriculum.lessons.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('kind', sa.String(30), primary_key=True),
        sa.Column('team', sa.Integer, sa.ForeignKey('cms_workspaces.id', ondelete='CASCADE'), nullable=False, index=True))


def downgrade():
    op.drop_table('cms_coverage_assignments')
