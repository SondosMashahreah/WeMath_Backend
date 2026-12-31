from datetime import datetime, timezone
from sqlalchemy.exc import IntegrityError
import pytest

from app.api.studio import learner_view, remove
from app.models import User, StudentProfile, Member, Recipient, Classroom, Task
from app.models.activity import TimedAttempt


def test_leaving_keeps_submission_private_even_after_rejoining(client):
    with client.db_sessions() as db:
        db.add_all([User(id=i, username=f"sample{i}", full_name="Test", password_hash="unused")
                    for i in (1, 2)])
        db.flush()
        db.add(StudentProfile(user_id=2, grade=1))
        db.add(Classroom(id=1, owner=1, book_id="book1", name="Test", code="T123"))
        db.flush()
        db.add(Member(room=1, learner=2, approved=True))
        now = datetime.now(timezone.utc)
        db.add(Task(id=1, room=1, lesson="lesson1-1", activity="quiz", resource_key="1",
                    revision="a", title="Test", goal="", instructions="", created=now, due=now.date()))
        db.flush()
        db.add(Recipient(task=1, learner=2, submitted=now, result={"score": 5}))
        db.commit()
        assert len(learner_view(db, 2, False)["tasks"]) == 1
        remove(db, db.get(Member, (1, 2)))
        db.commit()
        db.add(Member(room=1, learner=2, approved=True))
        db.commit()
        assert learner_view(db, 2, False)["tasks"] == []
        row = db.get(Recipient, (1, 2))
        assert row.revoked_at and row.result == {"score": 5}


def test_deadline_cannot_outlive_missing_attempt(client):
    with client.db_sessions() as db:
        db.add(TimedAttempt(attempt="missing"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
