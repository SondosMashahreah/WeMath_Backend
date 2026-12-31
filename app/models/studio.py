from datetime import date, datetime
from sqlalchemy import DateTime, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class Classroom(Base):
    __tablename__ = 'studio_classes'
    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[int] = mapped_column(ForeignKey('users.id'), index=True)
    name: Mapped[str] = mapped_column(String(100))
    book_id: Mapped[str] = mapped_column(ForeignKey('wemath_curriculum.books.id'))
    code: Mapped[str] = mapped_column(String(16), unique=True)
    taught: Mapped[list] = mapped_column(JSON, default=list)
    archived: Mapped[bool] = mapped_column(default=False)


class Member(Base):
    __tablename__ = 'studio_members'
    room: Mapped[int] = mapped_column(ForeignKey('studio_classes.id'), primary_key=True)
    learner: Mapped[int] = mapped_column(ForeignKey('users.id'), primary_key=True, index=True)
    approved: Mapped[bool] = mapped_column(default=False)
    team: Mapped[str] = mapped_column(String(60), default='')


class Task(Base):
    __tablename__ = 'studio_tasks'
    id: Mapped[int] = mapped_column(primary_key=True)
    room: Mapped[int] = mapped_column(ForeignKey('studio_classes.id'), index=True)
    lesson: Mapped[str] = mapped_column(ForeignKey('wemath_curriculum.lessons.id'))
    activity: Mapped[str] = mapped_column(String(24))
    resource_key: Mapped[str] = mapped_column(String(100))
    revision: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(180))
    goal: Mapped[str] = mapped_column(String(500))
    instructions: Mapped[str] = mapped_column(String(1000))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due: Mapped[date]
    cancelled: Mapped[bool] = mapped_column(default=False)


class Recipient(Base):
    __tablename__ = 'studio_recipients'
    task: Mapped[int] = mapped_column(ForeignKey('studio_tasks.id'), primary_key=True)
    learner: Mapped[int] = mapped_column(ForeignKey('users.id'), primary_key=True, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict | None] = mapped_column(JSON)
