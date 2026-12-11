"""Private activity attempts, resumable checkpoints and practice outcomes."""
from alembic import op
import sqlalchemy as sa
revision='wemath_activity_20261211'
down_revision='wemath_games_20261124'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('activity_attempts',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('student_id',sa.Integer(),sa.ForeignKey('users.id',ondelete='CASCADE'),nullable=False),
        sa.Column('lesson_id',sa.Text(),sa.ForeignKey('wemath_curriculum.lessons.id',ondelete='CASCADE'),nullable=False),
        *[sa.Column(key,sa.String(size),nullable=False) for key,size in [('activity',24),('resource_key',100),('content_revision',64),('request_key',36),('title',180),('status',16)]],
        *[sa.Column(key,sa.Integer(),nullable=False) for key in ['version','active_seconds','hints_used','interactions']],
        sa.Column('checkpoint',sa.JSON(),nullable=False),sa.Column('result',sa.JSON(),nullable=True),
        sa.Column('last_write_key',sa.String(36),nullable=True),sa.Column('last_write_hash',sa.String(64),nullable=True),
        sa.Column('started_at',sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column('completed_at',sa.DateTime(timezone=True),nullable=True),
        sa.UniqueConstraint('student_id','request_key',name='uq_activity_start_request'))
    op.create_index('ix_activity_attempts_student_id','activity_attempts',['student_id'])
    op.create_index('ix_activity_attempts_lesson_id','activity_attempts',['lesson_id'])


def downgrade():
    op.drop_table('activity_attempts')
