"""Grade calendars and one daily attempt per student."""
from alembic import op
import sqlalchemy as sa

revision = "wemath_daily_20261227"
down_revision = "wemath_insights_20261212"
branch_labels = depends_on = None


def upgrade():
    op.create_table("daily_challenges",
        sa.Column("grade", sa.Integer, primary_key=True),
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("scheduled", sa.Boolean, nullable=False),
        sa.Column("question", sa.JSON, nullable=False),
        sa.CheckConstraint("grade BETWEEN 1 AND 12"))
    op.create_table("daily_attempts",
        sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("grade", sa.Integer, nullable=False),
        sa.Column("started", sa.DateTime(timezone=True), nullable=False),
        sa.Column("choice", sa.Integer),
        sa.Column("earned", sa.Integer, nullable=False),
        sa.ForeignKeyConstraint(["grade","day"], ["daily_challenges.grade","daily_challenges.day"]))
    op.create_index("ix_daily_grade_day", "daily_attempts", ["grade", "day"])


def downgrade():
    op.drop_table("daily_attempts")
    op.drop_table("daily_challenges")
