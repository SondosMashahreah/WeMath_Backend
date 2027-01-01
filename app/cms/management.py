"""Platform administration. Account changes and audit events commit together."""
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from app.db.database import get_db
from app.models import (ActivityAttempt, Classroom, Member, ParentChild, Role,
                        StudentProfile, User, UserRole)
from app.platform.models import PlatformEntry
from app.services.family_service import reserve_slot
from app.core.config import settings
from .dependencies import admin
from . import responses
from .models import Audit, Content, MediaAsset
from .schemas import Strict
from .service import audit, get_user_roles

router = APIRouter(prefix='/api/cms', tags=['Administration'], dependencies=[Depends(admin)])


@router.get('/overview', response_model=responses.Overview)
def overview(days: int = Query(30, ge=1, le=365), db=Depends(get_db)):
    today = datetime.now(timezone.utc).date()
    start = datetime.combine(today - timedelta(days=days-1), datetime.min.time(), timezone.utc)

    def count(model, *conditions):
        return select(func.count()).select_from(model).where(*conditions).scalar_subquery()

    def daily(stamp):
        day = func.date(stamp)
        return {str(k): v for k, v in db.execute(select(day, func.count()).where(stamp >= start).group_by(day))}

    signups, changes = daily(User.created_at), daily(Audit.created_at)
    dates = [str(start.date() + timedelta(days=n)) for n in range(days)]
    # Count accounts in one scan. Independent scalar subqueries avoid
    # multiplying unrelated rows and let each date range use its own index.
    users, enabled, links, learners, completed, media_bytes = db.execute(
        select(
            func.count(User.id),
            func.count().filter(User.is_active),
            count(ParentChild),
            select(func.count(func.distinct(ActivityAttempt.student_id)))
            .where(ActivityAttempt.updated_at >= start).scalar_subquery(),
            count(ActivityAttempt, ActivityAttempt.completed_at >= start),
            select(func.coalesce(func.sum(MediaAsset.size), 0)).scalar_subquery(),
        ).select_from(User)
    ).one()
    return dict(users=users, enabled=enabled, links=links, learners=learners,
                completed=completed,
                roles=dict(db.execute(select(Role.name, func.count(UserRole.id)).outerjoin(
                    UserRole, UserRole.role_id == Role.id).group_by(Role.name)).all()),
                content=dict(db.execute(select(Content.status, func.count()).where(Content.module != "student_library").group_by(Content.status)).all()),
                media_bytes=media_bytes,
                storage=settings.CMS_STORAGE,
                series=[dict(day=d, registrations=signups.get(d, 0), actions=changes.get(d, 0)) for d in dates])


def brief(u):
    return dict(id=u.id, name=u.full_name, username=u.username, active=u.is_active)


@router.get('/accounts', response_model=responses.AccountsPage)
def accounts(q: str = Query('', max_length=100), role: str = '', active: bool | None = None,
             offset: int = Query(0, ge=0), db=Depends(get_db)):
    filters = []
    if q.strip():
        filters.append(or_(*(field.icontains(q.strip(), autoescape=True)
                             for field in (User.full_name, User.username, User.email))))
    if role:
        filters.append(User.id.in_(select(UserRole.user_id).join(Role).where(Role.name == role)))
    if active is not None:
        filters.append(User.is_active == active)
    users = db.scalars(select(User).where(*filters).order_by(User.id.desc()).offset(offset).limit(25)).all()
    ids = [u.id for u in users]
    roles, family = {i: [] for i in ids}, {i: [] for i in ids}
    for uid, name in db.execute(select(UserRole.user_id, Role.name).join(Role).where(UserRole.user_id.in_(ids))):
        roles[uid].append(name)
    for own, other, relation in [(ParentChild.child_id, ParentChild.parent_id, 'parent'),
                                  (ParentChild.parent_id, ParentChild.child_id, 'child')]:
        for uid, u in db.execute(select(own, User).join(User, User.id == other).where(own.in_(ids))):
            family[uid].append(dict(**brief(u), relation=relation))
    return dict(total=db.scalar(select(func.count(User.id)).where(*filters)),
                roles=list(db.scalars(select(Role.name).order_by(Role.name))),
                items=[dict(**brief(u), roles=roles[u.id], email=u.email, family=family[u.id],
                            version=u.token_version, created=u.created_at) for u in users])


@router.get('/accounts/{uid}/classes', response_model=list[responses.AccountClass])
def classes(uid: int, db=Depends(get_db)):
    q = select(Classroom, Member, User).join(User, User.id == Classroom.owner).outerjoin(
        Member, (Member.room == Classroom.id) & (Member.learner == uid)).where(
        or_(Classroom.owner == uid, Member.learner == uid))
    return [dict(id=c.id, name=c.name, teacher=t.full_name, archived=c.archived,
                 approved=m.approved if m else None) for c, m, t in db.execute(q)]


class Edit(Strict):
    name: str = Field(min_length=2, max_length=150)
    email: EmailStr | None
    active: bool
    version: int


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'تعارض في بيانات الحساب أو الربط. حدّث الصفحة وراجع البيانات.') from None


@router.patch('/accounts/{uid}', response_model=responses.Acknowledged)
def edit(uid: int, data: Edit, user=Depends(admin), db=Depends(get_db)):
    row = db.scalar(select(User).where(User.id == uid).with_for_update())
    if not row:
        raise HTTPException(404, 'الحساب غير موجود')
    if db.scalar(select(Audit.id).where(Audit.target == str(uid), Audit.action == "privacy.approved").limit(1)):
        raise HTTPException(409, "لا يمكن تعديل حساب محذوف")
    if uid == user.id or {"admin","supervisor"}.intersection(get_user_roles(db, uid)):
        raise HTTPException(403, 'حسابات الإدارة محمية')
    if row.token_version != data.version:
        raise HTTPException(409, 'تغيّر الحساب. أعد تحميل البيانات')
    changes = []
    if row.is_active != data.active:
        changes.append('enable' if data.active else 'disable')
        row.is_active = data.active
    if row.full_name != data.name:
        changes.append('name')
        row.full_name = data.name
    if row.email != data.email:
        if data.email and db.scalar(select(User.id).where(User.id != uid, func.lower(User.email) == data.email.lower())):
            raise HTTPException(409, 'البريد مستخدم بالفعل')
        changes.append('email')
        row.email, row.is_verified = data.email.lower() if data.email else None, False
    if changes:
        row.token_version += 1
        for field in changes:
            audit(db, user, 'account.' + field, uid)
        commit(db)
    return {'ok': True}


class Transfer(Strict):
    previous: int | None
    parent: int | None


@router.put('/accounts/{uid}/parent', response_model=responses.Acknowledged)
def transfer(uid: int, data: Transfer, user=Depends(admin), db=Depends(get_db)):
    ids = {uid, data.previous, data.parent} - {None}
    people = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)).order_by(User.id).with_for_update())}
    if len(people) != len(ids):
        raise HTTPException(404, 'الحساب غير موجود')
    if set(get_user_roles(db, uid)) - {'student'}:
        raise HTTPException(403, 'الربط متاح لحسابات الطلاب المستقلة فقط')
    if uid == data.parent or 'student' not in get_user_roles(db, uid) or not db.get(StudentProfile, uid):
        raise HTTPException(422, 'اختر حساب طالب')
    link = db.scalar(select(ParentChild).where(ParentChild.child_id == uid).with_for_update())
    if (link.parent_id if link else None) != data.previous:
        raise HTTPException(409, 'تغيّر الربط. راجع الحساب من جديد')
    if data.previous == data.parent:
        raise HTTPException(422, 'لم يتغيّر الربط')
    if data.parent is not None:
        if 'parent' not in get_user_roles(db, data.parent) or not people[data.parent].is_active:
            raise HTTPException(422, 'اختر ولي أمر فعّالًا')
        slot = reserve_slot(db, data.parent)
        if not link:
            link = ParentChild(child_id=uid)
            db.add(link)
        link.parent_id, link.slot = data.parent, slot
    else:
        db.delete(link)
    people[uid].token_version += 1
    audit(db, user, 'family.transfer', f'{uid}: {data.previous or "-"} → {data.parent or "-"}')
    commit(db)
    return {'ok': True}


@router.get('/teacher-history', response_model=responses.HistoryPage)
def history(q: str = Query('', max_length=100), offset: int = Query(0, ge=0), db=Depends(get_db)):
    filters = [PlatformEntry.section == 'teacher_resources', PlatformEntry.title.icontains(q, autoescape=True)]
    rows = db.scalars(select(PlatformEntry).where(*filters).order_by(PlatformEntry.id).offset(offset).limit(25))
    return dict(items=[dict(id=r.id, title=r.title, summary=r.summary, published=r.published) for r in rows],
                total=db.scalar(select(func.count()).select_from(PlatformEntry).where(*filters)))


class Availability(Strict):
    id: str = Field(max_length=80)
    published: bool


@router.patch('/teacher-history', response_model=responses.Acknowledged)
def availability(data: Availability, user=Depends(admin), db=Depends(get_db)):
    row = db.scalar(select(PlatformEntry).where(PlatformEntry.section == 'teacher_resources',
                                               PlatformEntry.id == data.id).with_for_update())
    if not row:
        raise HTTPException(404, 'المادة غير موجودة')
    row.published = data.published
    audit(db, user, 'teacher.history', f'{row.id} → {row.published}')
    commit(db)
    return {'ok': True}
