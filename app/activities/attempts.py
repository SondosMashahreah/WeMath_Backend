"""Attempt transaction boundary shared by the learner API and the deadline worker."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import select, exists, and_, or_, func
from sqlalchemy.orm import aliased

from app.activities.contracts import digest
from app.activities.lesson_map import percent
from app.domain.assessment import completion_result, deadline
from app.domain.learning import DomainError
from app.models import User
from app.models.activity import ActivityAttempt, TimedAttempt
from app.services.learning_service import lesson_resources, record_progress, student_lesson


class StaleAttempt(DomainError):
    def __init__(self):
        super().__init__("عُدّلت المحاولة من نافذة أخرى؛ أعد تحميل النسخة المحفوظة", 409)


def resource(db,user_id,lesson_id,activity,key):
    lesson=lesson_resources(db,user_id,lesson_id)
    group=next((r for r in lesson['resources'] if r['id']==activity),None)
    if not group or group.get('demo'):raise DomainError('لا يُسجّل المحتوى التجريبي كتعلّم فعلي', 404)
    items=group.get('items') or ([dict(group,content_id='resource',title=group.get('label',activity))] if group.get('text') or group.get('url') else [])
    item=next((r for r in items if str(r.get('content_id'))==key),None)
    if not item:raise DomainError('المادة غير منشورة أو لم تعد متاحة', 404)
    return item,digest(item)


def history(offset, user, db):
    rows=db.scalars(select(ActivityAttempt).where(ActivityAttempt.student_id==user.id)
        .order_by(ActivityAttempt.started_at.desc(),ActivityAttempt.id.desc()).offset(offset).limit(31)).all()
    return dict(items=[{k:getattr(r,k) for k in ('id','title','status','started_at','result','activity')}
                       for r in rows[:30]],more=len(rows)>30)


def payload(row, item=None):
    progress = {'percent': percent(row, item), 'deadline':deadline(row,item),'server_now':datetime.now(timezone.utc)} if item is not None else {}
    return progress | {'last_write_key':row.last_write_key} | {key:getattr(row,key) for key in ('id','lesson_id','activity','resource_key','content_revision','title','status','version','checkpoint','active_seconds','hints_used','interactions','result','started_at','updated_at','completed_at')}


def lock_student(db,user):
    db.scalar(select(User).where(User.id==user.id).with_for_update())


def start(data,user, db):
    lock_student(db,user)
    item,revision=resource(db,user.id,data.lesson_id,data.activity,data.resource_key)
    duplicate=db.scalar(select(ActivityAttempt).where(ActivityAttempt.student_id==user.id,ActivityAttempt.request_key==data.request_key))
    if duplicate:
        if (duplicate.lesson_id,duplicate.activity,duplicate.resource_key)!=(data.lesson_id,data.activity,data.resource_key):raise DomainError('مفتاح الطلب مستخدم لنشاط آخر', 409)
        if duplicate.content_revision!=revision:raise DomainError('تم تحديث المحتوى؛ أعد فتح النشاط', 409)
        return payload(duplicate, item)
    scope = (
        ActivityAttempt.student_id == user.id,
        ActivityAttempt.lesson_id == data.lesson_id,
        ActivityAttempt.activity == data.activity,
        ActivityAttempt.resource_key == data.resource_key,
    )
    latest = db.scalar(select(ActivityAttempt).where(*scope).order_by(
        ActivityAttempt.started_at.desc(), ActivityAttempt.id.desc()
    ).limit(1))
    limit = (item.get("rules") or {}).get("attempts")
    if latest and latest.content_revision == revision:
        if not data.restart or (limit and latest.status != "completed"):
            return payload(latest, item)
    if limit:
        used = db.scalar(select(func.count()).select_from(ActivityAttempt).where(
            *scope, ActivityAttempt.content_revision == revision
        ))
        if used >= limit:
            raise DomainError("استنفدت عدد المحاولات المسموح به", 409)

    now = datetime.now(timezone.utc)
    row = ActivityAttempt(
        id=str(uuid.uuid4()), student_id=user.id, lesson_id=data.lesson_id,
        activity=data.activity, resource_key=data.resource_key, content_revision=revision,
        request_key=data.request_key, title=item.get("title", "نشاط"), checkpoint={},
        started_at=now, updated_at=now,
    )
    due = deadline(row, item)
    if due:
        db.add(TimedAttempt(attempt=row.id, due=due))
    db.add(row)
    db.commit()
    return payload(row, item) | {"content_changed": bool(latest and latest.content_revision != revision)}


def save(attempt_id:str,data,user, db):
    lock_student(db,user)
    row=db.get(ActivityAttempt,attempt_id)
    if not row or row.student_id!=user.id:raise DomainError('المحاولة غير موجودة', 404)
    item,revision=resource(db,user.id,row.lesson_id,row.activity,row.resource_key)
    if row.content_revision!=revision:raise DomainError('تم تحديث المادة؛ أعد فتح النشاط لبدء نسخة جديدة', 409)
    write_hash=digest(data.model_dump())
    if row.last_write_key==data.request_key:
        if row.last_write_hash!=write_hash:raise DomainError('محتوى الطلب المكرر مختلف', 409)
        return payload(row, item)
    if row.status=='completed' and deadline(row,item) and datetime.now(timezone.utc)>=deadline(row,item):
        return payload(row,item)
    if row.version!=data.version:raise StaleAttempt()
    if row.status=='completed':raise DomainError('المحاولة مكتملة؛ ابدأ محاولة جديدة', 409)
    now = datetime.now(timezone.utc)
    previous = row.updated_at.replace(tzinfo=timezone.utc) if row.updated_at.tzinfo is None else row.updated_at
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
        row.result = completion_result(row.activity, item, row.checkpoint,
                                       row.interactions, row.active_seconds, expired=expired)
        row.status = "completed"
        row.completed_at = now
    row.updated_at = now
    row.version += 1
    row.last_write_key = data.request_key
    row.last_write_hash = write_hash
    if data.complete:
        db.flush()
        record_progress(db,user.id,row.lesson_id,'completed')
    db.commit()
    return payload(row, item)


def recent(offset, user, db):
    newer = aliased(ActivityAttempt)
    superseded = exists(select(newer.id).where(
        newer.student_id == ActivityAttempt.student_id,
        newer.lesson_id == ActivityAttempt.lesson_id,
        newer.activity == ActivityAttempt.activity,
        newer.resource_key == ActivityAttempt.resource_key,
        or_(newer.started_at > ActivityAttempt.started_at,
            and_(newer.started_at == ActivityAttempt.started_at, newer.id > ActivityAttempt.id)),
    ))
    rows = db.scalars(select(ActivityAttempt).where(
        ActivityAttempt.student_id == user.id,
        ActivityAttempt.activity != "class_activity",
        ~superseded,
    ).order_by(ActivityAttempt.updated_at.desc(), ActivityAttempt.id.desc()).offset(offset).limit(20)).all()
    items=[]
    for row in rows:
        try:
            _,revision=resource(db,user.id,row.lesson_id,row.activity,row.resource_key)
        except DomainError:
            continue
        lesson=student_lesson(db,user.id,row.lesson_id)
        items.append({**payload(row),'content_changed':revision!=row.content_revision,'book_id':lesson.unit.book_id,'unit_id':lesson.unit_id,'lesson_title':lesson.title})
    return {'items':items}
