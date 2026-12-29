"""Publisher-only views of attempts on the active published revision."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.activities.contracts import digest
from app.domain.assessment import apply_mark, is_choice, is_correct
from app.db.database import get_db
from app.models import User
from app.models.activity import ActivityAttempt as Attempt
from .dependencies import admin
from .models import PublishedResource
from . import service

router = APIRouter(prefix="/api/cms", tags=["Content management"])


def paper(db,user,cid):
    row=service.content_access(db,user,cid)
    live=db.get(PublishedResource,cid)
    if not live or live.resource_type!='quiz':
        raise HTTPException(404,'لا يوجد اختبار طلاب منشور')
    return live.payload, (Attempt.activity=='quiz',Attempt.resource_key==str(cid),
        Attempt.lesson_id==live.lesson_id,Attempt.content_revision==digest(live.payload),Attempt.status=='completed')


@router.get('/content/{cid}/papers')
def papers(cid:int,user=Depends(admin),db=Depends(get_db)):
    item,filters=paper(db,user,cid)
    questions=item['questions']
    wrong=[0]*len(questions)
    pending=[]
    count=0
    for a,name in db.execute(select(Attempt,User.full_name).join(User,User.id==Attempt.student_id).where(*filters)):
        count+=1
        answers=a.checkpoint.get('answers',{})
        marks=a.result.get('marks',{})
        for i,q in enumerate(questions):
            key=str(i)
            if is_choice(q):
                wrong[i]+=not is_correct(q, answers.get(key))
            elif key in marks:
                wrong[i]+=marks[key]<q.get('points',1)
            else:
                pending.append(dict(id=a.id,name=name,index=i,answer=answers.get(key)))
    return dict(questions=questions,wrong=wrong,pending=pending,count=count)


class Mark(BaseModel):
    attempt:str
    index:int
    points:int


@router.post('/content/{cid}/papers')
def mark(cid:int,data:Mark,user=Depends(admin),db=Depends(get_db)):
    item,filters=paper(db,user,cid)
    a=db.scalar(select(Attempt).where(*filters,Attempt.id==data.attempt).with_for_update())
    qs=item['questions']
    if not a or not 0<=data.index<len(qs):
        raise HTTPException(404,'راجعي المحاولة')
    a.result = apply_mark(a.result, qs[data.index], data.index, data.points)
    service.audit(db,user,'quiz.grade',f'{a.id}/{data.index}')
    db.commit()
    return {'ok':True}
