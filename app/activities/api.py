"""Authentication, validation and routing for student attempts."""
from fastapi import APIRouter, Depends, Query
from app.db.database import get_db
from app.activities import attempts
from app.activities.contracts import Save, Start, AttemptView
from app.activities.dependencies import ready, student
from app.activities.dashboard import student_dashboard

router = APIRouter(prefix="/api/learning/activities", tags=["Activity checkpoints"],
                   dependencies=[Depends(ready)])


@router.get("/history")
def history(offset: int = Query(0, ge=0), user=Depends(student), db=Depends(get_db)):
    return attempts.history(offset, user, db)


@router.post("/start", response_model=AttemptView, response_model_exclude_unset=True)
def start(data: Start, user=Depends(student), db=Depends(get_db)):
    """Reuse request_key for a retry of this same start. Another resource or revision conflicts."""
    return attempts.start(data, user, db)


@router.put("/{attempt_id}", response_model=AttemptView, response_model_exclude_unset=True)
def save(attempt_id: str, data: Save, user=Depends(student), db=Depends(get_db)):
    """Submit the current version and a unique request_key. The latest identical retry
    returns the saved attempt. Changed payloads or stale versions can return 409."""
    return attempts.save(attempt_id, data, user, db)


@router.get("/recent")
def recent(offset: int = Query(0, ge=0), user=Depends(student), db=Depends(get_db)):
    return attempts.recent(offset, user, db)


@router.get("/dashboard")
def dashboard(user=Depends(student), db=Depends(get_db)):
    return student_dashboard(db, user.id)
