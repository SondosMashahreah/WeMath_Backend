"""Assisted recovery for accounts without a verified email address."""
import hashlib
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ForeignKey, Column, Integer, String, select

from app.auth.limits import consume
from app.auth.password import hash_password, verify_password
from app.cms.dependencies import admin
from app.cms.service import audit
from app.db.base import Base
from app.db.database import get_db
from app.models import User
from app.services.auth_service import get_user_roles

router = APIRouter(tags=["Account recovery"])
ELIGIBLE = {"student", "teacher", "parent"}
TTL = 600


class Recovery(Base):
    __tablename__ = "security_recovery"
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, autoincrement=False)
    digest = Column(String(64), unique=True, nullable=False)
    until = Column(Integer, nullable=False, index=True)
    version = Column(Integer, nullable=False)


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=128)
    version: int


class Redeem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=32, max_length=32)
    password: str = Field(min_length=12, max_length=128)


def eligible(db, target):
    if not target or not target.is_active:
        return False
    roles = set(get_user_roles(db, target.id))
    return bool(roles) and roles <= ELIGIBLE


def digest(code):
    return hashlib.sha256(code.encode()).hexdigest()


@router.post("/api/cms/accounts/{uid}/recovery")
def issue(uid: int, proof: Proof, actor=Depends(admin), db=Depends(get_db)):
    consume(db, "recovery-admin", actor.id, 8, 300)
    version = actor.token_version
    db.refresh(actor)
    if (not actor.is_active or version != actor.token_version
            or not verify_password(proof.password, actor.password_hash)):
        raise HTTPException(403, "تعذّر تأكيد هوية المسؤول")
    target = db.scalar(select(User).where(User.id == uid).with_for_update())
    if not eligible(db, target) or target.token_version != proof.version:
        raise HTTPException(409, "راجعي حالة الحساب وصلاحياته ثم حدّثي الصفحة")
    code = secrets.token_urlsafe(24)
    db.merge(Recovery(user_id=uid, digest=digest(code), until=int(time.time()) + TTL,
                      version=target.token_version))
    audit(db, actor, "auth.recovery_issued", uid)
    db.commit()
    return {"code": code, "expires_in": TTL}


@router.post("/api/auth/recover", status_code=204)
def redeem(data: Redeem, db=Depends(get_db)):
    error = HTTPException(400, "الرمز غير صالح أو انتهت مدته")
    key = digest(data.code)
    uid = db.scalar(select(Recovery.user_id).where(Recovery.digest == key))
    if uid is None:
        raise error
    target = db.scalar(select(User).where(User.id == uid).with_for_update())
    ticket = db.scalar(select(Recovery).where(Recovery.user_id == uid, Recovery.digest == key)
                       .with_for_update())
    if (not ticket or ticket.until <= time.time() or not eligible(db, target)
            or target.token_version != ticket.version):
        raise error
    target.password_hash = hash_password(data.password)
    target.token_version += 1
    db.delete(ticket)
    audit(db, target, "auth.recovered", uid)
    db.commit()
