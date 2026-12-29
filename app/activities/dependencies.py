from fastapi import Depends, HTTPException
from sqlalchemy import inspect

from app.auth.dependencies import require_roles
from app.db.database import get_db

student = require_roles('student')

def ready(db=Depends(get_db)):
    if not inspect(db.get_bind()).has_table('activity_attempts'):
        raise HTTPException(503,'سجل التقدم غير مهيأ؛ يلزم تطبيق تحديث قاعدة البيانات')
