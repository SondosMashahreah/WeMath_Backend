"""Content version, release and export endpoints."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, AwareDatetime
from sqlalchemy import select, func

from app.db.database import get_db
from app.models import User
from .dependencies import staff
from .history import Revision, capture
from .models import Content
from . import service

router = APIRouter(prefix="/api/cms", tags=["Content management"])


@router.get('/content/{cid}/timeline')
def timeline(cid:int, user=Depends(staff), db=Depends(get_db)):
    row = service.content_access(db,user,cid)
    rows = db.execute(select(Revision.version,Revision.action,Revision.stamp,Revision.due,
        Revision.error,User.full_name).outerjoin(User,User.id==Revision.actor)
        .where(Revision.content==cid).order_by(Revision.version.desc()))
    return dict(author=db.get(User,row.author_id).full_name if row.author_id else None,
                items=[dict(r._mapping) for r in rows])


@router.get('/content/{cid}/timeline/{version}')
def retrieve(cid:int,version:int,user=Depends(staff),db=Depends(get_db)):
    service.content_access(db,user,cid)
    entry=db.get(Revision,(cid,version))
    if not entry:
        raise HTTPException(404,'النسخة غير متاحة')
    return dict(title=entry.title,payload=entry.data)


@router.get('/similar')
def similar(workspace_id:int,module:str,title:str,exclude:int=0,user=Depends(staff),db=Depends(get_db)):
    service.workspace_access(db,user,workspace_id,module)
    return list(db.scalars(select(Content.id).where(Content.workspace_id==workspace_id,
        Content.module==module,Content.id!=exclude,Content.status!='archived',
        func.lower(func.trim(Content.title))==title.strip().lower()).limit(10)))


class Release(BaseModel):
    version:int
    due:AwareDatetime|None


@router.post('/content/{cid}/release')
def schedule(cid:int,data:Release,user=Depends(staff),db=Depends(get_db)):
    row=service.content_access(db,user,cid,lock=True)
    service.workspace_access(db,user,row.workspace_id,row.module,publish=True)
    service.check_version(row,data.version)
    if data.due:
        if row.status not in ('draft','review') or data.due<=datetime.now(timezone.utc):
            raise HTTPException(422,'اختاري موعدًا مستقبليًا لمسودة أو مادة قيد المراجعة')
        from copy import deepcopy
        service.validate_publish(db,Content(module=row.module,workspace_id=row.workspace_id,title=row.title,payload=deepcopy(row.payload)))
    entry=capture(db,row)
    entry.due=data.due
    entry.publisher=user.id
    entry.error=None
    service.audit(db,user,'content.schedule' if data.due else 'content.cancel',cid)
    db.commit()
    return {'ok':True}


@router.get('/content/{cid}/word', response_class=Response, responses={200: {'content': {
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': {
        'schema': {'type': 'string', 'format': 'binary'}}}}})
def export_word(cid:int,version:int,answers:bool=False,user=Depends(staff),db=Depends(get_db)):
    from .paper_export import MIME, word
    row=service.content_access(db,user,cid)
    service.check_version(row,version)
    if row.module not in ('worksheet','quiz'):
        raise HTTPException(422,'اختاري ورقة عمل أو اختبارًا')
    return Response(word(row,answers),media_type=MIME)
