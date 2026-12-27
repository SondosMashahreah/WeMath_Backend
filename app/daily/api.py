"""Publication is evaluated on the server at local midnight, even after a cold start."""
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from app.auth.dependencies import require_roles
from app.db.database import get_db
from app.models.learning import StudentProfile
from app.cms.service import audit
from .models import Challenge, Attempt

ZONE = ZoneInfo("Asia/Hebron")
DAY = timedelta(days=1)
admin, student = require_roles("admin"), require_roles("student")


def no_cache(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/api/daily", tags=["Daily challenge"], dependencies=[Depends(no_cache)])


def clock():
    return datetime.now(timezone.utc)


def local_day():
    return clock().astimezone(ZONE).date()


def midnight(day):
    return datetime.combine(day + DAY, time.min, ZONE).astimezone(timezone.utc)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Question(Strict):
    prompt: str = Field(min_length=1, max_length=2000)
    options: list[Annotated[str, StringConstraints(min_length=1, max_length=300)]] = Field(min_length=4, max_length=4)
    answer: int = Field(ge=0, le=3)
    explanation: str = Field(min_length=1, max_length=4000)
    seconds: int | None = Field(default=None, ge=10, le=3600)
    points: int = Field(ge=1, le=100)

    @model_validator(mode="after")
    def distinct(self):
        if len(set(self.options)) != 4:
            raise ValueError("يجب أن تكون الخيارات الأربعة مختلفة")
        return self


class Slot(Strict):
    day: date
    scheduled: bool
    version: int = Field(ge=0)
    question: Question


class Batch(Strict):
    grade: int = Field(ge=1, le=12)
    month: date
    slots: list[Slot] = Field(min_length=1, max_length=31)


def calendar(db, grade, month):
    if not 2020 <= month.year <= 2100:
        raise HTTPException(422, "السنة خارج نطاق التقويم")
    first = month.replace(day=1)
    end = (first + timedelta(days=32)).replace(day=1)
    rows = db.scalars(select(Challenge).where(Challenge.grade == grade,
        Challenge.day >= first, Challenge.day < end).order_by(Challenge.day))
    started = set(db.scalars(select(Attempt.day).where(Attempt.grade == grade,
        Attempt.day >= first, Attempt.day < end).distinct()))
    today = local_day()
    return dict(today=today, month=first, grade=grade, slots=[
        dict(day=r.day, version=r.version, scheduled=r.scheduled, question=r.question,
             locked=r.day < today or r.day in started) for r in rows])


@router.get("/calendar")
def get_calendar(grade: int = Query(ge=1, le=12), month: date | None = None,
                 user=Depends(admin), db=Depends(get_db)):
    return calendar(db, grade, month or local_day())


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "تغيّرت البيانات، حدّث الصفحة قبل المتابعة") from None


@router.put("/calendar")
def save_calendar(body: Batch, user=Depends(admin), db=Depends(get_db)):
    grade = body.grade
    days = {s.day for s in body.slots}
    if not 2020 <= body.month.year <= 2100 or len(days) != len(body.slots) or any(d.replace(day=1) != body.month for d in days):
        raise HTTPException(422, "اختاري أيامًا مختلفة من الشهر نفسه")
    current = {r.day:r for r in db.scalars(select(Challenge).where(
        Challenge.grade == grade, Challenge.day.in_(days)).order_by(Challenge.day).with_for_update())}
    if min(days) < local_day() or db.scalar(select(Attempt.student_id).where(
            Attempt.grade == grade, Attempt.day.in_(days)).limit(1)) is not None:
        raise HTTPException(409, "لا يمكن تعديل يوم مضى أو بدأ فيه أحد الطلاب")
    for slot in body.slots:
        row = current.get(slot.day)
        if slot.version != (row.version if row else 0):
            raise HTTPException(409, "عدّل مسؤول آخر الجدول. أعيدي تحميل التقويم")
    for slot in body.slots:
        row = current.get(slot.day) or Challenge(grade=grade, day=slot.day)
        row.version = slot.version + 1
        row.question = slot.question.model_dump()
        row.scheduled = slot.scheduled
        db.add(row)
        audit(db, user, "content.daily", f"{grade}/{slot.day}/{row.version}")
    commit(db)
    return calendar(db, grade, body.month)


class Start(Strict):
    day: date
    version: int = Field(ge=1)
    grade: int = Field(ge=1, le=12)


class Submission(Start):
    choice: int = Field(ge=0, le=3)


def stats(db, uid, day, missed=False):
    total = db.scalar(select(func.sum(Attempt.earned)).where(Attempt.student_id == uid)) or 0
    if missed:
        return dict(total=total, streak=0)
    wins = db.scalars(select(Attempt.day).where(Attempt.student_id == uid, Attempt.earned > 0,
                       Attempt.day <= day).order_by(Attempt.day.desc()))
    streak = 0
    expected = day
    for won in wins:
        if not streak and won == day - DAY:
            expected = won
        if won != expected:
            break
        streak += 1
        expected -= DAY
    return dict(total=total, streak=streak)


def deadline(row, attempt):
    start = attempt.started
    if start.tzinfo is None:  # SQLite stores UTC without a zone.
        start = start.replace(tzinfo=timezone.utc)
    end = midnight(row.day)
    seconds = row.question["seconds"]
    return min(end, start + timedelta(seconds=seconds)) if seconds else end


def view(db, uid, grade, day, row, attempt):
    now = clock()
    missed = attempt is not None and not attempt.earned and (
        attempt.choice is not None or now >= deadline(row, attempt))
    result = dict(day=day, grade=grade, now=now, next_day=midnight(day), **stats(db, uid, day, missed))
    if not row or not row.scheduled:
        return dict(result, state="empty")
    q = row.question
    result.update(version=row.version, points=q["points"], seconds=q["seconds"])
    if not attempt:
        return dict(result, state="ready")
    end = deadline(row, attempt)
    result.update(prompt=q["prompt"], options=q["options"], deadline=end)
    if attempt.choice is None and now < end:
        return dict(result, state="active")
    return dict(result, state="expired" if attempt.choice is None else "done",
                choice=attempt.choice, earned=attempt.earned,
                answer=q["answer"], explanation=q["explanation"])


def current(db, uid, action=None):
    # Serialize starts and answers for this learner. A shared question lock
    # allows classmates to start together but excludes calendar edits.
    profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == uid).with_for_update()) if action else db.get(StudentProfile, uid)
    if not profile or not profile.grade:
        raise HTTPException(422, "أكمل بيانات صفّك أولًا")
    day = local_day()
    grade = profile.grade
    query = select(Challenge).where(Challenge.grade == grade, Challenge.day == day)
    row = db.scalar(query.with_for_update(read=True) if action else query)
    attempt = db.get(Attempt, (uid, day))
    if attempt and attempt.grade != grade:
        raise HTTPException(409, "سبق أن بدأت تحدي اليوم في صف آخر. عد غدًا")
    if action:
        now = clock()
        if (action.day != day or now >= midnight(day) or action.grade != grade or not row
                or not row.scheduled or action.version != row.version):
            raise HTTPException(409, "تغيّر التحدي، حدّث الصفحة")
        if isinstance(action, Submission):
            if not attempt:
                raise HTTPException(409, "ابدأ التحدي أولًا")
            if attempt.choice is None and now < deadline(row, attempt):
                attempt.choice = action.choice
                attempt.earned = row.question["points"] if action.choice == row.question["answer"] else 0
        elif not attempt:
            attempt = Attempt(student_id=uid, day=day, grade=grade, started=now)
            db.add(attempt)
        commit(db)
    return view(db, uid, grade, day, row, attempt)


@router.get("/today")
def today(user=Depends(student), db=Depends(get_db)):
    return current(db, user.id)


@router.post("/start")
def start(body: Start, user=Depends(student), db=Depends(get_db)):
    return current(db, user.id, body)


@router.post("/submit")
def submit(body: Submission, user=Depends(student), db=Depends(get_db)):
    return current(db, user.id, body)
