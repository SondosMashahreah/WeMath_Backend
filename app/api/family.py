from typing import Literal
from app.services.family_commands import change
from app.schemas.api import AccountView, Children
from app.domain.learning import MAX_CHILDREN
from app.activities.dependencies import ready
from app.activities.dashboard import learning_dashboard
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.auth.limits import login_budget
from app.auth.dependencies import require_roles
from app.db.database import get_db
from app.models.user import User
from app.schemas.auth import ChildCreateRequest, ChildUpdateRequest, LoginRequest, PasswordResetRequest
from app.services import family_service as family
from app.services.learning_service import progress_summary, results_summary

router = APIRouter(prefix="/api/parents", tags=["Family"])
parent_user = require_roles("parent")


@router.get("/children", response_model=Children)
def children(parent: User = Depends(parent_user), db: Session = Depends(get_db)):
    return {"limit": MAX_CHILDREN, "children": family.list_children(db, parent.id)}


@router.post("/children", status_code=201, response_model=AccountView)
def create_child(data: ChildCreateRequest, parent: User = Depends(parent_user), db: Session = Depends(get_db)):
    return change(db, parent, "create", data)


@router.post("/children/link", status_code=201, response_model=AccountView)
def link_child(data: LoginRequest, parent: User = Depends(parent_user), db: Session = Depends(get_db)):
    login_budget(db, data.username)
    return change(db, parent, "link", data)


@router.put("/children/link", response_model=AccountView)
def ensure_link(data: LoginRequest, parent: User = Depends(parent_user), db: Session = Depends(get_db)):
    """Ensure the student is linked to this parent. Retries recheck credentials and return
    the current account without consuming another slot or repeating the audit entry."""
    login_budget(db, data.username)
    return change(db, parent, "link", data, ensure=True)


@router.patch("/children/{child_id}", response_model=AccountView)
def edit_child(child_id: int, data: ChildUpdateRequest, parent: User = Depends(parent_user), db: Session = Depends(get_db)):
    return change(db, parent, "edit", data, child_id)


@router.put("/children/{child_id}/password", status_code=204)
def reset_password(child_id: int, data: PasswordResetRequest, parent: User = Depends(parent_user), db: Session = Depends(get_db)):
    change(db, parent, "password", data, child_id)


@router.get("/children/{child_id}/progress")
def child_progress(child_id: int, parent: User = Depends(parent_user), db: Session = Depends(get_db)):
    family.owned_child(db, parent.id, child_id)
    return progress_summary(db, child_id)


@router.get("/children/{child_id}/results")
def child_results(child_id: int, parent: User = Depends(parent_user), db: Session = Depends(get_db)):
    family.owned_child(db, parent.id, child_id)
    return results_summary(db, child_id)


@router.get("/children/{child_id}/learning", dependencies=[Depends(ready)])
def learning_report(child_id: int, view: Literal["summary", "detail"] = "detail",
                    parent: User = Depends(parent_user), db: Session = Depends(get_db)):
    family.owned_child(db, parent.id, child_id)
    return learning_dashboard(db, child_id, family_view=view)
