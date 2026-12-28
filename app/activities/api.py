"""Private, versioned practice checkpoints. Completion is not a mastery claim."""
from app.activities.lesson_map import percent
import hashlib
import json
import uuid
from datetime import datetime, timezone, timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, inspect, exists, and_, or_
from sqlalchemy.orm import aliased
from app.auth.dependencies import require_roles
from app.db.database import get_db
from app.domain.learning import DomainError
from app.models import User
from app.models.activity import ActivityAttempt
from app.services.learning_service import lesson_resources, student_lesson

router = APIRouter(prefix='/api/learning/activities', tags=['Activity checkpoints'])
student = require_roles('student')

def ready(db=Depends(get_db)):
    if not inspect(db.get_bind()).has_table('activity_attempts'):
        raise HTTPException(503,'سجل التقدم غير مهيأ؛ يلزم تطبيق تحديث قاعدة البيانات')

router.dependencies.append(Depends(ready))
UUID_PATTERN = r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
Activity = Literal['quiz','worksheet','film','activity','game','story_video']


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Start(Strict):
    lesson_id: str = Field(min_length=1,max_length=200)
    activity: Activity
    resource_key: str = Field(min_length=1,max_length=100)
    request_key: str = Field(pattern=UUID_PATTERN)
    restart: bool = False


def answered(question,index,answers):
    value=answers.get(str(index))
    def text(v):
        return isinstance(v,str) and bool(v.strip())
    if question.get('options'):
        return (type(value) is int and 0<=value<len(question['options']) and
                (not question.get('correction') or value!=1 or text(answers.get('fix'+str(index)))))
    if question.get('type')=='line':
        return isinstance(value,list) and bool(value) and all(type(n) is int and
            question.get('line_start',-6)<=n<=question.get('line_end',6) for n in value)
    if question.get('type')=='table':
        value={} if value is None else value
        return isinstance(value,dict) and all(cell or text(value.get(f'{i}-{j}'))
            for i,row in enumerate(question['grid']) for j,cell in enumerate(row))
    return text(value)


class Save(Strict):
    version: int = Field(ge=1)
    request_key: str = Field(pattern=UUID_PATTERN)
    checkpoint: dict = Field(default_factory=dict)
    active_seconds: int = Field(ge=0,le=86400)
    hints_used: int = Field(ge=0,le=3)
    interactions: int = Field(ge=0,le=100000)
    complete: bool = False

    @field_validator('checkpoint')
    @classmethod
    def bounded(cls,value):
        def walk(v,depth=0):
            if depth>8: raise ValueError('نقطة الحفظ متداخلة أكثر من المسموح')
            if isinstance(v,dict):
                if (len(v)>100 and v is not value.get('answers')) or any(len(k)>150 or k in ('__proto__','constructor','prototype') for k in v): raise ValueError('حقول حفظ غير صالحة')
                for child in v.values():walk(child,depth+1)
            elif isinstance(v,list):
                if len(v)>1000:raise ValueError('قائمة الحفظ طويلة')
                for child in v:walk(child,depth+1)
            elif isinstance(v,str) and len(v)>4000:raise ValueError('نص الحفظ طويل')
        walk(value)
        try: encoded=json.dumps(value,allow_nan=False)
        except ValueError:raise ValueError('قيم حفظ غير صالحة') from None
        if len(encoded.encode())>4*1024*1024:raise ValueError('تجاوز حجم الإجابات ٤ ميغابايت')
        return value


def resource(db,user_id,lesson_id,activity,key):
    lesson=lesson_resources(db,user_id,lesson_id)
    group=next((r for r in lesson['resources'] if r['id']==activity),None)
    if not group or group.get('demo'):raise HTTPException(404,'لا يُسجّل المحتوى التجريبي كتعلّم فعلي')
    items=group.get('items') or ([dict(group,content_id='resource',title=group.get('label',activity))] if group.get('text') or group.get('url') else [])
    item=next((r for r in items if str(r.get('content_id'))==key),None)
    if not item:raise HTTPException(404,'المادة غير منشورة أو لم تعد متاحة')
    return item,digest(item)


def deadline(row,item):
    minutes=(item.get('rules') or {}).get('minutes')
    if minutes and item.get('questions'):
        start=row.started_at
        return (start if start.tzinfo else start.replace(tzinfo=timezone.utc))+timedelta(minutes=minutes)


@router.get('/history')
def history(offset:int=Query(0,ge=0),user=Depends(student),db=Depends(get_db)):
    rows=db.scalars(select(ActivityAttempt).where(ActivityAttempt.student_id==user.id)
        .order_by(ActivityAttempt.started_at.desc(),ActivityAttempt.id.desc()).offset(offset).limit(31)).all()
    return dict(items=[{k:getattr(r,k) for k in ('id','title','status','started_at','result','activity')}
                       for r in rows[:30]],more=len(rows)>30)


def payload(row, item=None):
    progress = {'percent': percent(row, item), 'deadline':deadline(row,item),'server_now':datetime.now(timezone.utc)} if item is not None else {}
    return progress | {'last_write_key':row.last_write_key} | {key:getattr(row,key) for key in ('id','lesson_id','activity','resource_key','content_revision','title','status','version','checkpoint','active_seconds','hints_used','interactions','result','started_at','updated_at','completed_at')}


def lock_student(db,user):
    db.scalar(select(User).where(User.id==user.id).with_for_update())


@router.post('/start')
def start(data:Start,user=Depends(student),db=Depends(get_db)):
    lock_student(db,user)
    item,revision=resource(db,user.id,data.lesson_id,data.activity,data.resource_key)
    duplicate=db.scalar(select(ActivityAttempt).where(ActivityAttempt.student_id==user.id,ActivityAttempt.request_key==data.request_key))
    if duplicate:
        if (duplicate.lesson_id,duplicate.activity,duplicate.resource_key)!=(data.lesson_id,data.activity,data.resource_key):raise HTTPException(409,'مفتاح الطلب مستخدم لنشاط آخر')
        if duplicate.content_revision!=revision:raise HTTPException(409,'تم تحديث المحتوى؛ أعد فتح النشاط')
        return payload(duplicate, item)
    latest=db.scalar(select(ActivityAttempt).where(ActivityAttempt.student_id==user.id,ActivityAttempt.lesson_id==data.lesson_id,ActivityAttempt.activity==data.activity,ActivityAttempt.resource_key==data.resource_key).order_by(ActivityAttempt.started_at.desc(),ActivityAttempt.id.desc()).limit(1))
    if latest and latest.content_revision==revision and not data.restart:return payload(latest, item)
    limit=(item.get('rules') or {}).get('attempts')
    if limit:
        if latest and latest.content_revision==revision and latest.status!='completed':
            return payload(latest,item)
        from sqlalchemy import func
        used=db.scalar(select(func.count()).select_from(ActivityAttempt).where(
            ActivityAttempt.student_id==user.id, ActivityAttempt.lesson_id==data.lesson_id,
            ActivityAttempt.activity==data.activity,ActivityAttempt.resource_key==data.resource_key,
            ActivityAttempt.content_revision==revision))
        if used>=limit:
            raise HTTPException(409,'استنفدت عدد المحاولات المسموح به')
    row=ActivityAttempt(id=str(uuid.uuid4()),student_id=user.id,lesson_id=data.lesson_id,activity=data.activity,resource_key=data.resource_key,content_revision=revision,request_key=data.request_key,title=item.get('title','نشاط'),checkpoint={},started_at=datetime.now(timezone.utc),updated_at=datetime.now(timezone.utc))
    if deadline(row,item):
        from app.cms.lifecycle import TimedAttempt
        db.add(TimedAttempt(attempt=row.id,due=deadline(row,item)))
    db.add(row);db.commit();return payload(row, item) | {'content_changed':bool(latest and latest.content_revision!=revision)}


@router.put('/{attempt_id}')
def save(attempt_id:str,data:Save,user=Depends(student),db=Depends(get_db)):
    lock_student(db,user)
    row=db.get(ActivityAttempt,attempt_id)
    if not row or row.student_id!=user.id:raise HTTPException(404,'المحاولة غير موجودة')
    item,revision=resource(db,user.id,row.lesson_id,row.activity,row.resource_key)
    if row.content_revision!=revision:raise HTTPException(409,'تم تحديث المادة؛ أعد فتح النشاط لبدء نسخة جديدة')
    write_hash=digest(data.model_dump())
    if row.last_write_key==data.request_key:
        if row.last_write_hash!=write_hash:raise HTTPException(409,'محتوى الطلب المكرر مختلف')
        return payload(row, item)
    if row.status=='completed' and deadline(row,item) and datetime.now(timezone.utc)>=deadline(row,item):
        return payload(row,item)
    if row.version!=data.version:raise HTTPException(409,'عُدّلت المحاولة من نافذة أخرى؛ أعد تحميل النسخة المحفوظة')
    if row.status=='completed':raise HTTPException(409,'المحاولة مكتملة؛ ابدأ محاولة جديدة')
    now=datetime.now(timezone.utc);previous=row.updated_at.replace(tzinfo=timezone.utc) if row.updated_at.tzinfo is None else row.updated_at
    end=deadline(row,item)
    expired=bool(end and now>=end and item.get('questions'))
    if expired:
        data.checkpoint=row.checkpoint
        data.complete=True
        now=end
    # Count only bounded elapsed increments, never trusting arbitrary client durations.
    delta=max(0,data.active_seconds-row.active_seconds)
    row.active_seconds+=min(delta,max(0,int((now-previous).total_seconds())+2),60)
    row.hints_used=max(row.hints_used,data.hints_used)
    row.interactions=max(row.interactions,data.interactions)
    row.checkpoint=data.checkpoint
    if data.complete:
        questions=item.get('questions') or []
        if questions:
            answers=data.checkpoint.get('answers',{})
            if not isinstance(answers,dict) or not expired and any(not answered(q,i,answers) for i,q in enumerate(questions)):
                raise HTTPException(422,'أكملي الإجابات قبل التصحيح')
        elif item.get('game'):
            if data.checkpoint.get('workspace.ready') is not True:
                raise HTTPException(422,'لم تنتهِ اللعبة بعد')
        else:
            videos=[m['asset_id'] for m in item.get('media',[]) if m['kind']=='video']
            if item.get('url') and row.activity in ('film','story_video'):
                videos.append('source')
            if videos and not all(data.checkpoint.get('ended.'+key) is True for key in videos):
                raise HTTPException(422,'لم تنتهِ مشاهدة الفيديو بعد')
            if not videos and (not row.interactions or row.active_seconds<5):
                raise HTTPException(422,'تابع قراءة النشاط والتفاعل معه قبل إكماله')
        row.status='completed';row.completed_at=now
        if questions and row.activity != "worksheet":
            graded=[(i,q) for i,q in enumerate(questions) if q.get('type','mcq') in ('true_false','mcq')]
            score=sum(q.get('points',1) for i,q in graded if type(answers.get(str(i))) is int and answers[str(i)]==q['correct'])
            row.result={'score':score,'max_score':sum(q.get('points',1) for _,q in graded),'kind':'practice','mastery_assessed':False}
            if not graded:
                row.result={'kind':'participation','mastery_assessed':False}
        else:row.result={'kind':'participation','mastery_assessed':False}
        if row.activity=='quiz' and questions:
            row.result={**row.result, 'ungraded':len(questions)-len(graded)}
    row.updated_at=now;row.version+=1;row.last_write_key=data.request_key;row.last_write_hash=write_hash
    if data.complete:
        from app.services.learning_service import record_progress
        db.flush()
        record_progress(db,user.id,row.lesson_id,'completed')
    db.commit();return payload(row, item)


@router.get('/recent')
def recent(offset:int=Query(0,ge=0),user=Depends(student),db=Depends(get_db)):
    newer=aliased(ActivityAttempt)
    superseded=exists(select(newer.id).where(newer.student_id==ActivityAttempt.student_id,newer.lesson_id==ActivityAttempt.lesson_id,newer.activity==ActivityAttempt.activity,newer.resource_key==ActivityAttempt.resource_key,or_(newer.started_at>ActivityAttempt.started_at,and_(newer.started_at==ActivityAttempt.started_at,newer.id>ActivityAttempt.id))))
    rows=db.scalars(select(ActivityAttempt).where(ActivityAttempt.student_id==user.id,ActivityAttempt.activity!="class_activity",~superseded).order_by(ActivityAttempt.updated_at.desc(),ActivityAttempt.id.desc()).offset(offset).limit(20)).all()
    items=[]
    for row in rows:
        try:
            _,revision=resource(db,user.id,row.lesson_id,row.activity,row.resource_key)
        except HTTPException as error:
            if error.status_code in (403,404,409): continue
            raise
        except DomainError:
            continue
        lesson=student_lesson(db,user.id,row.lesson_id)
        items.append({**payload(row),'content_changed':revision!=row.content_revision,'book_id':lesson.unit.book_id,'unit_id':lesson.unit_id,'lesson_title':lesson.title})
    return {'items':items}
