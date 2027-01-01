"""A live quiz belongs to the student, independent of browser tab or chat path."""
from datetime import datetime, timezone
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import aliased

from app.activities.attempts import resource
from app.domain.learning import DomainError
from app.models.activity import ActivityAttempt as A, TimedAttempt


def exam_reply(db, uid):
    other = aliased(A)
    newer = exists().where(
        other.student_id == A.student_id, other.activity == A.activity,
        other.lesson_id == A.lesson_id, other.resource_key == A.resource_key,
        or_(other.started_at > A.started_at,
            and_(other.started_at == A.started_at, other.id > A.id)))
    pending = select(A).outerjoin(TimedAttempt, TimedAttempt.attempt == A.id).where(
        A.student_id == uid, A.activity == "quiz", A.status == "started",
        A.completed_at.is_(None), ~newer,
        or_(TimedAttempt.due.is_(None), TimedAttempt.due > datetime.now(timezone.utc))
    ).order_by(A.updated_at.desc())
    for attempt in db.scalars(pending):
        try:
            _, revision = resource(db, uid, attempt.lesson_id, "quiz", attempt.resource_key)
        except DomainError as exc:
            if exc.status in (403, 404):
                continue
            raise
        if revision == attempt.content_revision:
            return {"reply": "أنت الآن في اختبار، وما بقدر أساعدك قبل ما تسلّم إجاباتك. بالتوفيق!",
                    "private_reply": True, "exam_locked": True}
    return None
