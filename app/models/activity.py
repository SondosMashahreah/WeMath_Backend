from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class ActivityAttempt(Base):
    __tablename__ = 'activity_attempts'
    __table_args__ = (UniqueConstraint('student_id', 'request_key', name='uq_activity_start_request'),
                      CheckConstraint("version >= 1 AND active_seconds >= 0 AND hints_used >= 0 AND interactions >= 0",
                                      name="ck_wm_attempt_counts"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    lesson_id: Mapped[str] = mapped_column(ForeignKey('wemath_curriculum.lessons.id', ondelete='CASCADE'), index=True)
    activity: Mapped[str] = mapped_column(String(24))
    resource_key: Mapped[str] = mapped_column(String(100))
    content_revision: Mapped[str] = mapped_column(String(64))
    request_key: Mapped[str] = mapped_column(String(36))
    title: Mapped[str] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(16), default='started')
    version: Mapped[int] = mapped_column(Integer, default=1)
    checkpoint: Mapped[dict] = mapped_column(JSON, default=dict)
    active_seconds: Mapped[int] = mapped_column(Integer, default=0)
    hints_used: Mapped[int] = mapped_column(Integer, default=0)
    interactions: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    last_write_key: Mapped[str | None] = mapped_column(String(36), nullable=True)
    last_write_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TimedAttempt(Base):
    __tablename__ = "cms_attempt_deadlines"
    attempt: Mapped[str] = mapped_column(String(36), ForeignKey(
        "activity_attempts.id", ondelete="CASCADE", deferrable=True, initially="DEFERRED"
    ), primary_key=True)
    due: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
