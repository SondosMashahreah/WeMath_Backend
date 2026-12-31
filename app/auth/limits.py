"""Atomic fixed-window limits shared by all application workers."""
import hashlib
import hmac
import time

from fastapi import Depends, HTTPException, Request
from sqlalchemy import CheckConstraint, Column, Integer, String, delete
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core.config import settings
from app.db.base import Base
from app.db.database import get_db


class RequestWindow(Base):
    __tablename__ = "security_windows"
    __table_args__ = (CheckConstraint("hits > 0", name="ck_wm_window_hits"),)
    key = Column(String(64), primary_key=True)
    until = Column(Integer, index=True, nullable=False)
    hits = Column(Integer, nullable=False)


def consume(db, category, identity, limit, seconds):
    now = int(time.time())
    until = now - now % seconds + seconds
    raw = f"rate:{category}:{until}:{identity}".encode()
    key = hmac.new(settings.JWT_SECRET_KEY.encode(), raw, hashlib.sha256).hexdigest()
    engine = db.get_bind()
    insert = sqlite_insert if engine.dialect.name == "sqlite" else postgres_insert
    table = RequestWindow.__table__
    stmt = insert(table).values(key=key, until=until, hits=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[table.c.key], set_={"hits": table.c.hits + 1},
        where=table.c.hits < limit,
    ).returning(table.c.hits)
    # Failed authentication must not roll back the attempt counter.
    with engine.begin() as conn:
        allowed = conn.scalar(stmt)
    if not allowed:
        raise HTTPException(429, "طلبات كثيرة. انتظري قليلًا ثم حاولي مجددًا.",
                            headers={"Retry-After": str(until - now)})


def login_budget(db, username):
    consume(db, "credentials", username.strip().casefold(), 12, 300)


def request_budget(request: Request, db=Depends(get_db)):
    if request.method not in {"POST", "PATCH", "PUT", "DELETE"}:
        return
    path = request.scope["route"].path
    peer = request.client.host if request.client else "unknown"
    if path.startswith("/api/ai/"):
        consume(db, "chat", peer, 40, 60)
    elif path in {"/api/auth/register", "/api/platform/teachers/register"}:
        consume(db, "registration", peer, 30, 300)
    elif path.startswith(("/api/auth/", "/api/platform/teachers/login")) or path.endswith(
        ("/children/link", "/password", "/recovery")
    ):
        consume(db, "access", peer, 90, 60)
    elif path == "/api/cms/media":
        consume(db, "upload", peer, 60, 60)


def purge_windows(db):
    db.execute(delete(RequestWindow).where(RequestWindow.until <= int(time.time())))
