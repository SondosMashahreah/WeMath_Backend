from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, CheckConstraint
from app.db.base import Base


class Challenge(Base):
    __tablename__ = "daily_challenges"
    __table_args__ = (CheckConstraint("grade BETWEEN 1 AND 12"),)
    grade = Column(Integer, primary_key=True)
    day = Column(Date, primary_key=True)
    version = Column(Integer, nullable=False)
    scheduled = Column(Boolean, nullable=False)
    question = Column(JSON, nullable=False)


class Attempt(Base):
    __tablename__ = "daily_attempts"
    __table_args__ = (
        CheckConstraint("earned >= 0 AND (choice IS NULL OR choice BETWEEN 0 AND 3)", name="ck_wm_daily_points"),
        ForeignKeyConstraint(["grade", "day"], ["daily_challenges.grade", "daily_challenges.day"]),
        Index("ix_daily_grade_day", "grade", "day"),
    )
    student_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day = Column(Date, primary_key=True)
    grade = Column(Integer, nullable=False)
    started = Column(DateTime(timezone=True), nullable=False)
    choice = Column(Integer)
    earned = Column(Integer, nullable=False, default=0)
