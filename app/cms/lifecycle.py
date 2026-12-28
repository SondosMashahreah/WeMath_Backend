"""Private content snapshots and scheduled releases."""
import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import Depends, HTTPException
from pydantic import BaseModel, AwareDatetime
from sqlalchemy import Column, Integer, String, JSON, DateTime, select, func
from app.db.base import Base
from app.db.database import get_db, SessionLocal, engine
from app.models import User
from app.models.activity import ActivityAttempt as Attempt
from app.activities.api import digest
from .api import router, staff, admin
from .models import Content, PublishedResource
from . import service


class TimedAttempt(Base):
    __tablename__='cms_attempt_deadlines'
    attempt=Column(String(36),primary_key=True)
    due=Column(DateTime(timezone=True),index=True)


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


@router.get('/content/{cid}/timeline')
def timeline(cid:int, user=Depends(staff), db=Depends(get_db)):
    row = service.content_access(db,user,cid)
    rows = db.execute(select(Revision.version,Revision.action,Revision.stamp,Revision.due,
        Revision.error,User.full_name).outerjoin(User,User.id==Revision.actor)
        .where(Revision.content==cid).order_by(Revision.version.desc()))
    return dict(author=db.get(User,row.author_id).full_name if row.author_id else None,
                items=[dict(r._mapping) for r in rows])


@router.get('/content/{cid}/timeline/{version}')
def retrieve(cid:int,version:int,user=Depends(staff),db=Depends(get_db)):
    service.content_access(db,user,cid)
    entry=db.get(Revision,(cid,version))
    if not entry:
        raise HTTPException(404,'النسخة غير متاحة')
    return dict(title=entry.title,payload=entry.data)


@router.get('/similar')
def similar(workspace_id:int,module:str,title:str,exclude:int=0,user=Depends(staff),db=Depends(get_db)):
    service.workspace_access(db,user,workspace_id,module)
    return list(db.scalars(select(Content.id).where(Content.workspace_id==workspace_id,
        Content.module==module,Content.id!=exclude,Content.status!='archived',
        func.lower(func.trim(Content.title))==title.strip().lower()).limit(10)))


class Release(BaseModel):
    version:int
    due:AwareDatetime|None


@router.post('/content/{cid}/release')
def schedule(cid:int,data:Release,user=Depends(staff),db=Depends(get_db)):
    row=service.content_access(db,user,cid,lock=True)
    service.workspace_access(db,user,row.workspace_id,row.module,publish=True)
    service.check_version(row,data.version)
    if data.due:
        if row.status not in ('draft','review') or data.due<=datetime.now(timezone.utc):
            raise HTTPException(422,'اختاري موعدًا مستقبليًا لمسودة أو مادة قيد المراجعة')
        from copy import deepcopy
        service.validate_publish(db,Content(module=row.module,workspace_id=row.workspace_id,title=row.title,payload=deepcopy(row.payload)))
    entry=capture(db,row)
    entry.due=data.due
    entry.publisher=user.id
    entry.error=None
    service.audit(db,user,'content.schedule' if data.due else 'content.cancel',cid)
    db.commit()
    return {'ok':True}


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
    from app.activities.api import Save, save
    import uuid
    ids=list(db.scalars(select(TimedAttempt.attempt).where(TimedAttempt.due<=func.now())
                        .order_by(TimedAttempt.due).limit(100)))
    for key in ids:
        try:
            a=db.get(Attempt,key)
            if a and a.status!='completed':
                save(key,Save(version=a.version,active_seconds=0,hints_used=0,interactions=0,request_key=str(uuid.uuid4())),db.get(User,a.student_id),db)
        except HTTPException as exc:
            db.rollback()
            if exc.status_code==409 and 'نافذة' in str(exc.detail):
                continue
            if exc.status_code not in (403,404,409):
                raise
        except Exception:
            db.rollback()
            logging.exception('Could not finish a timed paper')
            continue
        db.query(TimedAttempt).filter_by(attempt=key).delete()
        db.commit()


def tick():
    with SessionLocal() as db:
        dispatch(db)
        expire(db)


async def worker():
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:
            logging.exception('Scheduled publication failed')
        await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(app):
    if get_db in app.dependency_overrides:
        yield
        return
    Revision.__table__.create(engine,checkfirst=True)
    TimedAttempt.__table__.create(engine,checkfirst=True)
    job=asyncio.create_task(worker())
    try:
        yield
    finally:
        job.cancel()
        await asyncio.gather(job,return_exceptions=True)


def paper(db,user,cid):
    row=service.content_access(db,user,cid)
    live=db.get(PublishedResource,cid)
    if not live or live.resource_type!='quiz':
        raise HTTPException(404,'لا يوجد اختبار طلاب منشور')
    return live.payload, (Attempt.activity=='quiz',Attempt.resource_key==str(cid),
        Attempt.lesson_id==live.lesson_id,Attempt.content_revision==digest(live.payload),Attempt.status=='completed')


@router.get('/content/{cid}/papers')
def papers(cid:int,user=Depends(admin),db=Depends(get_db)):
    item,filters=paper(db,user,cid)
    questions=item['questions']
    wrong=[0]*len(questions)
    pending=[]
    count=0
    for a,name in db.execute(select(Attempt,User.full_name).join(User,User.id==Attempt.student_id).where(*filters)):
        count+=1
        answers=a.checkpoint.get('answers',{})
        marks=a.result.get('marks',{})
        for i,q in enumerate(questions):
            key=str(i)
            if q.get('type','mcq') in ('mcq','true_false'):
                wrong[i]+=answers.get(key)!=q['correct']
            elif key in marks:
                wrong[i]+=marks[key]<q.get('points',1)
            else:
                pending.append(dict(id=a.id,name=name,index=i,answer=answers.get(key)))
    return dict(questions=questions,wrong=wrong,pending=pending,count=count)


class Mark(BaseModel):
    attempt:str
    index:int
    points:int


@router.post('/content/{cid}/papers')
def mark(cid:int,data:Mark,user=Depends(admin),db=Depends(get_db)):
    item,filters=paper(db,user,cid)
    a=db.scalar(select(Attempt).where(*filters,Attempt.id==data.attempt).with_for_update())
    qs=item['questions']
    if not a or not 0<=data.index<len(qs):
        raise HTTPException(404,'راجعي المحاولة')
    q=qs[data.index]
    key=str(data.index)
    marks=a.result.get('marks',{})
    if key in marks or q.get('type','mcq') in ('mcq','true_false') or not 0<=data.points<=q.get('points',1):
        raise HTTPException(409,'السؤال مصحّح أو العلامة غير صالحة')
    result=a.result
    a.result={**result,'marks':{**marks,key:data.points},'kind':'practice',
        'score':result.get('score',0)+data.points,'max_score':result.get('max_score',0)+q.get('points',1),
        'ungraded':result['ungraded']-1}
    service.audit(db,user,'quiz.grade',f'{a.id}/{key}')
    db.commit()
    return {'ok':True}


@router.get('/content/{cid}/word')
def export_word(cid:int,version:int,answers:bool=False,user=Depends(staff),db=Depends(get_db)):
    from fastapi.responses import Response
    from .paper_export import MIME, word
    row=service.content_access(db,user,cid)
    service.check_version(row,version)
    if row.module not in ('worksheet','quiz'):
        raise HTTPException(422,'اختاري ورقة عمل أو اختبارًا')
    return Response(word(row,answers),media_type=MIME)
