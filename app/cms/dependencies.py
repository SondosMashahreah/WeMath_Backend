"""Shared FastAPI access checks for authoring, files and exam endpoints."""
from fastapi import Depends
from app.auth.dependencies import get_current_user, require_roles
from app.db.database import get_db
from .service import require_staff

admin = require_roles("admin")


def staff(user=Depends(get_current_user), db=Depends(get_db)):
    require_staff(db, user)
    return user
