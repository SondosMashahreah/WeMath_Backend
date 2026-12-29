"""Private snapshots and the publication schedule for each CMS version."""
from sqlalchemy import Column, DateTime, Integer, JSON, String, func

from app.db.base import Base


class Revision(Base):
    __tablename__ = "cms_history_v1"
    content = Column(Integer, primary_key=True)
    version = Column(Integer, primary_key=True)
    actor = Column(Integer)
    action = Column(String)
    title = Column(String)
    data = Column(JSON)
    stamp = Column(DateTime(timezone=True), server_default=func.now())
    due = Column(DateTime(timezone=True), index=True)
    publisher = Column(Integer)
    error = Column(String)


def capture(db, row, user=None, action='baseline'):
    entry = db.get(Revision, (row.id, row.version))
    if not entry:
        entry = Revision(content=row.id, version=row.version, actor=user.id if user else None,
                         action=action, title=row.title, data=row.payload)
        db.add(entry)
        db.flush()
    entry.due = None
    return entry
