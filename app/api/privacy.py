"""Self-service data rights. Serialise changes on the account, including admin decisions."""
import os
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, TypeAdapter, ValidationError
from sqlalchemy import delete, func, or_, select

from app.auth.portal import owner
from app.auth.limits import consume
from app.auth.password import hash_password, verify_password
from app.auth.recovery import Recovery
from app.cms.dependencies import admin
from app.cms.service import audit
from app.daily.models import Attempt as Daily
from app.db.database import get_db
from app.models import (ActivityAttempt, AssessmentResult, Audit, LessonProgress,
                        ParentChild, StudentProfile, User, UserRole)
from app.platform.models import CompetitionNotification, TeacherProfile
from app.platform.notifications import mail_choice
from app.services.auth_service import get_user_roles


def no_store(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/api/privacy", tags=["Privacy"], dependencies=[Depends(no_store)])
STATES = ("privacy.request", "privacy.cancel", "privacy.approved", "privacy.rejected")


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=128)


class Decision(Proof):
    decision: Literal["approve", "reject"]


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(strict=True)


def lock(db, user):
    version = user.token_version
    db.refresh(user, with_for_update=True)
    if not user.is_active or version != user.token_version:
        raise HTTPException(401, "تغيّر الحساب، سجّل الدخول مجددًا")


def verify(db, user, data):
    consume(db, "privacy", user.id, 10, 300)
    lock(db, user)
    if not verify_password(data.password, user.password_hash):
        raise HTTPException(403, "كلمة المرور غير صحيحة")


def eligible(db, user):
    roles = set(get_user_roles(db, user.id))
    return bool(roles) and roles <= {"student", "teacher", "parent"}


def latest(db, uid):
    return db.scalar(select(Audit).where(Audit.target == str(uid), Audit.action.in_(STATES))
                     .order_by(Audit.id.desc()).limit(1))


@router.get("/policy")
def policy():
    operator = os.getenv("WM_PRIVACY_OPERATOR", "").strip()
    try:
        email = TypeAdapter(EmailStr).validate_python(os.getenv("WM_PRIVACY_EMAIL", ""))
    except ValidationError:
        email = None
    return {"operator": operator[:150], "email": email,
            "draft": not (operator and email and os.getenv("WM_PRIVACY_REVIEWED") == "1")}


@router.get("/me")
def me(user=Depends(owner), db=Depends(get_db)):
    last = latest(db, user.id)
    roles = get_user_roles(db, user.id)
    return dict(username=user.username, can_request=eligible(db, user),
                state=last.action if last else None,
                mail_available=bool(user.email and "student" not in roles and eligible(db, user)),
                subscribed=db.scalar(select(mail_choice(user.id))) == "privacy.mail_on")


@router.put("/mail")
def mail(data: Choice, user=Depends(owner), db=Depends(get_db)):
    lock(db, user)
    if data.enabled and (not user.email or "student" in get_user_roles(db, user.id) or not eligible(db, user)):
        raise HTTPException(403, "الاشتراك غير متاح لهذا الحساب")
    if (db.scalar(select(mail_choice(user.id))) == "privacy.mail_on") != data.enabled:
        audit(db, user, "privacy.mail_on" if data.enabled else "privacy.mail_off", user.id)
        db.commit()
    return {"subscribed": data.enabled}


@router.post("/export")
def export(data: Proof, user=Depends(owner), db=Depends(get_db)):
    verify(db, user, data)

    def rows(model, names, key="student_id"):
        columns = [getattr(model, name) for name in names.split()]
        return [dict(r) for r in db.execute(select(*columns).where(getattr(model, key) == user.id)).mappings()]

    result = dict(account=rows(User, "username full_name email created_at", "id")[0],
                  roles=get_user_roles(db, user.id),
                  student=rows(StudentProfile, "grade track identity_number phone school directorate", "user_id"),
                  teacher=rows(TeacherProfile, "school", "user_id"),
                  progress=rows(LessonProgress, "lesson_id status last_activity started_at updated_at completed_at"),
                  results=rows(AssessmentResult, "title score max_score recorded_at"),
                  attempts=rows(ActivityAttempt, "lesson_id title activity status active_seconds started_at completed_at"),
                  daily=rows(Daily, "grade day earned started"),
                  privacy=me(user, db))
    audit(db, user, "privacy.export", user.id)
    db.commit()
    return result


@router.post("/deletion")
def request_deletion(data: Proof, user=Depends(owner), db=Depends(get_db)):
    verify(db, user, data)
    if not eligible(db, user):
        raise HTTPException(403, "حسابات الإدارة والفريق محمية")
    last = latest(db, user.id)
    if not last or last.action != "privacy.request":
        audit(db, user, "privacy.request", user.id)
        db.commit()
    return {"state": "privacy.request"}


@router.post("/cancel")
def cancel(user=Depends(owner), db=Depends(get_db)):
    lock(db, user)
    last = latest(db, user.id)
    if not last or last.action != "privacy.request":
        raise HTTPException(409, "لا يوجد طلب معلّق")
    audit(db, user, "privacy.cancel", user.id)
    db.commit()
    return {"state": "privacy.cancel"}


@router.get("/requests")
def queue(actor=Depends(admin), db=Depends(get_db)):
    current = select(func.max(Audit.id)).where(Audit.action.in_(STATES)).group_by(Audit.target)
    query = select(Audit.id, Audit.created_at, User.username).join(
        User, User.id == Audit.actor_id).where(Audit.action == "privacy.request",
                                              Audit.id.in_(current)).order_by(Audit.id)
    return [dict(row) for row in db.execute(query).mappings()]


def retire(db, user):
    # Keep the surrogate identity for shared content and result foreign keys.
    uid = user.id
    user.is_active = user.is_verified = False
    user.token_version += 1
    user.email = None
    user.username = "removed_" + secrets.token_hex(11)
    user.full_name = "حساب محذوف"
    user.password_hash = hash_password(secrets.token_urlsafe(40))
    profile = db.get(TeacherProfile, uid)
    if profile:
        profile.school = None
        profile.session_version += 1
    db.execute(delete(ParentChild).where(or_(ParentChild.parent_id == uid, ParentChild.child_id == uid)))
    for model in (StudentProfile, CompetitionNotification, Recovery, UserRole):
        db.execute(delete(model).where(model.user_id == uid))


@router.post("/requests/{request_id}")
def decide(request_id: int, data: Decision, actor=Depends(admin), db=Depends(get_db)):
    verify(db, actor, data)
    row = db.get(Audit, request_id)
    if not row or row.action != "privacy.request":
        raise HTTPException(404, "الطلب غير موجود")
    user = db.scalar(select(User).where(User.id == row.actor_id).with_for_update())
    if not user or user.id == actor.id or latest(db, user.id) != row:
        raise HTTPException(409, "تغيّرت حالة الطلب، حدّث القائمة")
    if data.decision == "approve":
        if not eligible(db, user):
            raise HTTPException(403, "تغيّرت صلاحيات الحساب، لا يمكن حذفه")
        retire(db, user)
        action = "privacy.approved"
    else:
        action = "privacy.rejected"
    audit(db, actor, action, user.id)
    db.commit()
    return {"state": action}
