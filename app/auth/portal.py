from fastapi import Depends, HTTPException
from app.auth.dependencies import get_current_user
from app.db.database import get_db
from app.platform.auth import bearer, teacher_required
from app.platform.domain import PlatformError


def owner(credentials=Depends(bearer), db=Depends(get_db)):
    if not credentials:
        raise HTTPException(401, "سجّل الدخول أولًا")
    try:
        return get_current_user(credentials.credentials, db)
    except HTTPException as exc:
        if exc.status_code != 401:
            raise
        try:
            return teacher_required(credentials, db)
        except PlatformError as error:
            raise HTTPException(error.status, error.message) from None
