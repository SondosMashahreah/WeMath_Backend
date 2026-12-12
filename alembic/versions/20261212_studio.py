"""Teacher classes, opt-in membership and assigned submissions."""
from alembic import op
import sqlalchemy as sa

revision = 'wemath_studio_20261212'
down_revision = 'wemath_activity_20261211'
branch_labels = depends_on = None


def upgrade():
    op.create_table('studio_classes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('owner', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('book_id', sa.Text(), nullable=False),
    sa.Column('code', sa.String(length=16), nullable=False),
    sa.Column('taught', sa.JSON(), nullable=False),
    sa.Column('archived', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['book_id'], ['wemath_curriculum.books.id'], ),
    sa.ForeignKeyConstraint(['owner'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    op.create_index(op.f('ix_studio_classes_owner'), 'studio_classes', ['owner'], unique=False)
    op.create_table('studio_members',
    sa.Column('room', sa.Integer(), nullable=False),
    sa.Column('learner', sa.Integer(), nullable=False),
    sa.Column('approved', sa.Boolean(), nullable=False),
    sa.Column('team', sa.String(length=60), nullable=False),
    sa.ForeignKeyConstraint(['learner'], ['users.id'], ),
    sa.ForeignKeyConstraint(['room'], ['studio_classes.id'], ),
    sa.PrimaryKeyConstraint('room', 'learner')
    )
    op.create_index(op.f('ix_studio_members_learner'), 'studio_members', ['learner'], unique=False)
    op.create_table('studio_tasks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('room', sa.Integer(), nullable=False),
    sa.Column('lesson', sa.Text(), nullable=False),
    sa.Column('activity', sa.String(length=24), nullable=False),
    sa.Column('resource_key', sa.String(length=100), nullable=False),
    sa.Column('revision', sa.String(length=64), nullable=False),
    sa.Column('title', sa.String(length=180), nullable=False),
    sa.Column('goal', sa.String(length=500), nullable=False),
    sa.Column('instructions', sa.String(length=1000), nullable=False),
    sa.Column('created', sa.DateTime(timezone=True), nullable=False),
    sa.Column('due', sa.Date(), nullable=False),
    sa.Column('cancelled', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['lesson'], ['wemath_curriculum.lessons.id'], ),
    sa.ForeignKeyConstraint(['room'], ['studio_classes.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_studio_tasks_room'), 'studio_tasks', ['room'], unique=False)
    op.create_table('studio_recipients',
    sa.Column('task', sa.Integer(), nullable=False),
    sa.Column('learner', sa.Integer(), nullable=False),
    sa.Column('submitted', sa.DateTime(timezone=True), nullable=True),
    sa.Column('result', sa.JSON(), nullable=True),
    sa.ForeignKeyConstraint(['learner'], ['users.id'], ),
    sa.ForeignKeyConstraint(['task'], ['studio_tasks.id'], ),
    sa.PrimaryKeyConstraint('task', 'learner')
    )
    op.create_index(op.f('ix_studio_recipients_learner'), 'studio_recipients', ['learner'], unique=False)


def downgrade():
    op.drop_table("studio_recipients")
    op.drop_table("studio_tasks")
    op.drop_table("studio_members")
    op.drop_table("studio_classes")
