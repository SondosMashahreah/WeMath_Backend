"""Background jobs. Both use the same services as interactive requests."""
import asyncio
from app.core import observability as obs
from app.core.config import settings
from contextlib import asynccontextmanager
from fastapi import HTTPException
from sqlalchemy import select, func

import time
from app.auth.limits import purge_windows
from app.auth.recovery import Recovery
from app.activities.contracts import Save
from app.activities.attempts import save, StaleAttempt
from app.domain.learning import DomainError
from app.db.database import get_db, SessionLocal, engine
from sqlalchemy import inspect
from app.models import User
from app.models.activity import ActivityAttempt as Attempt, TimedAttempt
from .models import Content
from .history import Revision, capture
from . import service


def dispatch(db):
    ids=db.execute(select(Revision.content,Revision.version).where(Revision.due<=func.now()).limit(50)).all()
    for cid,v in ids:
        row=db.scalar(select(Content).where(Content.id==cid).with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if not row:
            db.rollback()
            continue
        entry=db.scalar(select(Revision).where(Revision.content==cid,Revision.version==v,Revision.due<=func.now()).execution_options(populate_existing=True))
        if not entry:
            db.rollback()
            continue
        entry.due=None
        try:
            with db.begin_nested():
                actor=db.get(User,entry.publisher)
                if not actor or not actor.is_active or row.version!=v or row.status not in ('draft','review'):
                    raise HTTPException(409,'راجعي النسخة وصلاحية الناشر')
                service.require_staff(db,actor)
                service.workspace_access(db,actor,row.workspace_id,row.module,publish=True)
                service.publish(db,row)
                row.status='published'
                row.version+=1
                capture(db,row,actor,'published')
                service.audit(db,actor,'content.published',cid)
        except HTTPException as e:
            entry.error=str(e.detail)
        db.commit()


def expire(db):
    import uuid
    ids=list(db.scalars(select(TimedAttempt.attempt).where(TimedAttempt.due<=func.now())
                        .order_by(TimedAttempt.due).limit(100)))
    for key in ids:
        try:
            a=db.get(Attempt,key)
            if a and a.status!='completed':
                save(key,Save(version=a.version,active_seconds=0,hints_used=0,interactions=0,request_key=str(uuid.uuid4())),db.get(User,a.student_id),db)
        except StaleAttempt:
            db.rollback()
            continue
        except DomainError as exc:
            db.rollback()
            if exc.status not in (403,404,409):
                raise
        except Exception:
            db.rollback()
            obs.signal('job_attempt')
            continue
        db.query(TimedAttempt).filter_by(attempt=key).delete()
        db.commit()


def tick():
    with SessionLocal() as db:
        purge_windows(db)
        db.query(Recovery).filter(Recovery.until <= int(time.time())).delete()
        db.commit()
        dispatch(db)
        expire(db)


async def worker():
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:
            obs.signal('job_worker')
        try:
            await asyncio.to_thread(obs.notify, engine, settings)
        except Exception:
            obs.emit('alert_check_failed')
        await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(app):
    if get_db in app.dependency_overrides:
        yield
        return
    # Alembic owns DDL. Runtime connections need no CREATE permission.
    with engine.connect() as connection:
        schema = inspect(connection)
        required = {"security_windows", "security_recovery", "cms_history_v1",
                    "cms_attempt_deadlines", "studio_recipients"}
        if not required.issubset(schema.get_table_names()) or not any(
            c["name"] == "revoked_at" for c in schema.get_columns("studio_recipients")
        ):
            raise RuntimeError("Database upgrade required: python -m alembic upgrade head")
    job=asyncio.create_task(worker())
    try:
        yield
    finally:
        job.cancel()
        await asyncio.gather(job,return_exceptions=True)
