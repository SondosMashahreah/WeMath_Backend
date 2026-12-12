"""Current student connection signal and private notification receipts."""
import sqlalchemy as sa
from alembic import op

revision = 'wemath_insights_20261212'
down_revision = 'wemath_studio_20261212'
branch_labels = depends_on = None


def upgrade():
    op.create_table('student_signals',
        sa.Column('learner', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('seen', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires', sa.DateTime(timezone=True), nullable=False))
    op.create_table('notice_reads',
        sa.Column('viewer', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('key', sa.String(64), primary_key=True),
        sa.Column('seen', sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table('notice_reads')
    op.drop_table('student_signals')
