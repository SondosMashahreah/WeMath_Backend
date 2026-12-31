"""Students explicitly submit a result. No teacher endpoint reads private checkpoints."""
from collections import defaultdict
from datetime import date, datetime, timezone
from secrets import token_hex
from typing import Literal
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, inspect, delete, update
from app.cms.service import audit
from app.db.database import get_db
from app.platform.auth import teacher_required
from app.auth.dependencies import require_roles
from app.services.family_service import owned_child
from app.activities.contracts import digest, Activity
from app.models import User, CurriculumBook, CurriculumLesson, StudentProfile
from app.models.activity import ActivityAttempt
from app.models.studio import Classroom, Member, Task, Recipient
from app.cms.catalog import STUDENT_KINDS
from app.cms.models import PublishedResource
from app.games.models import TeacherGame

LOCAL = ZoneInfo('Asia/Jerusalem')
teacher = Depends(teacher_required)
student = Depends(require_roles('student'))
parent = Depends(require_roles('parent'))
database = Depends(get_db)


def check_schema(db=database):
    if not inspect(db.connection()).has_table('studio_recipients'):
        raise HTTPException(503, 'يلزم تطبيق تحديث قاعدة بيانات الصفوف أولًا')


router = APIRouter(prefix='/api/studio', dependencies=[Depends(check_schema)], tags=['Teaching studio'])


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class NewClass(Input):
    name: str = Field(min_length=2,max_length=100)
    book_id: str


class Join(Input):
    code: str = Field(min_length=16,max_length=16)


class Change(Input):
    action: Literal['approve','remove','group','rotate','archive','restore','taught','undo']
    learner: int | None = None
    team: str = Field(default='',max_length=60)
    lesson: str = ''


class Assignment(Input):
    lesson: str
    activity: Activity
    resource_key: str
    revision: str
    instructions: str = Field(default='',max_length=1000)
    goal: str = Field(default='',max_length=500)
    learners: set[int] = Field(min_length=1,max_length=500)
    due: date


def require(value, message='غير موجود', status=404):
    if not value:
        raise HTTPException(status, message)
    return value


def room_for(db, key, owner=None):
    room = db.scalar(select(Classroom).where(Classroom.id==key).with_for_update())
    require(room and (owner is None or room.owner==owner))
    return room


def eligible(profile, book):
    return bool(profile and profile.grade==book.grade and
                (book.grade not in (11,12) or profile.track) and
                (not book.classification_label or not profile.track or profile.track==book.classification_label))


def published(db, lessons):
    # The same publication snapshots used by the lesson player, excluding drafts.
    rows = db.execute(select(PublishedResource.lesson_id, PublishedResource.resource_type,
                             PublishedResource.payload).where(PublishedResource.resource_type.in_(STUDENT_KINDS), PublishedResource.lesson_id.in_(lessons))).all()
    rows += [(lesson,'game',payload) for lesson,payload in db.execute(
        select(TeacherGame.published_lesson_id, TeacherGame.published_payload)
        .where(TeacherGame.published_lesson_id.in_(lessons))) if payload]
    return {(lesson,kind,str(item['content_id'])):item for lesson,kind,item in rows}


def summary(room,book):
    return dict(id=room.id,name=room.name,grade=book.grade,book=book.title,
                track=book.classification_label,period=book.period_label,archived=room.archived)


def roster(db, room, book):
    return {m.learner:dict(id=m.learner,name=u.full_name,username=u.username,
                          team=m.team,approved=m.approved,eligible=eligible(p,book) and u.is_active)
            for m,u,p in db.execute(select(Member,User,StudentProfile)
              .join(User,Member.learner==User.id).join(StudentProfile,StudentProfile.user_id==User.id)
              .where(Member.room==room.id))}


def task_info(task, items):
    key = (task.lesson,task.activity,task.resource_key)
    current = key in items and digest(items[key])==task.revision
    return dict(id=task.id,lesson=task.lesson,activity=task.activity,resource_key=task.resource_key,
                title=task.title,goal=task.goal,instructions=task.instructions,due=task.due,
                available=current and not task.cancelled,cancelled=task.cancelled)


def status(rec, task, available):
    if rec.submitted:
        stamp=rec.submitted
        if stamp.tzinfo is None:
            stamp=stamp.replace(tzinfo=timezone.utc)
        return 'late' if stamp.astimezone(LOCAL).date()>task.due else 'done'
    if not available:
        return 'closed'
    return 'overdue' if datetime.now(LOCAL).date()>task.due else 'pending'


@router.post('/classes',status_code=201)
def create(data:NewClass,user=teacher,db=database):
    require(db.get(CurriculumBook,data.book_id))
    room=Classroom(owner=user.id,name=data.name,book_id=data.book_id,code=token_hex(8))
    db.add(room)
    db.flush()
    audit(db, user, 'class.create', room.id)
    db.commit()
    return {'id':room.id}


@router.get('/classes')
def classes(user=teacher,db=database):
    rooms=[]
    for room,book in db.execute(select(Classroom,CurriculumBook).join(CurriculumBook)
                                .where(Classroom.owner==user.id).order_by(Classroom.id.desc())):
        members=list(roster(db,room,book).values())
        tasks=db.scalars(select(Task.id).where(Task.room==room.id,Task.cancelled.is_(False))).all()
        rooms.append(dict(summary(room,book),students=sum(m['approved'] for m in members),
                          waiting=sum(not m['approved'] for m in members),tasks=len(tasks)))
    return {'rooms':rooms}


@router.get('/classes/{key}')
def detail(key:int,user=teacher,db=database):
    room=require(db.get(Classroom,key))
    require(room.owner==user.id)
    book=db.get(CurriculumBook,room.book_id)
    members=roster(db,room,book)
    lessons={l.id:dict(id=l.id,title=l.title,unit=u.title,items=[]) for u in book.units for l in u.lessons}
    items=published(db,list(lessons))
    for (lesson,kind,rid),item in items.items():
        lessons[lesson]['items'].append(dict(activity=kind,resource_key=rid,revision=digest(item),title=item['title'],
                                            goal=(item.get('game') or item).get('learning_goal','')))
    reports=[]
    goals=defaultdict(lambda:dict(total=0,submitted=0,points=0,maximum=0))
    targets=defaultdict(list)
    for rec in db.scalars(select(Recipient).join(Task).where(Task.room==key, Recipient.revoked_at.is_(None))):
        if rec.learner in members and members[rec.learner]['approved']:
            targets[rec.task].append(rec)
    for task in db.scalars(select(Task).where(Task.room==key).order_by(Task.id.desc())):
        info=task_info(task,items)
        results=[]
        for rec in targets[task.id]:
            result=rec.result or {}
            results.append(dict(learner=rec.learner,name=members[rec.learner]['name'],submitted=rec.submitted,
                                status=status(rec,task,info['available']),result=result))
            if task.goal and not task.cancelled:
                stats=goals[task.goal]
                stats['total']+=1
                stats['submitted']+=int(bool(rec.submitted))
                stats['points']+=result.get('score',0)
                stats['maximum']+=result.get('max_score',0)
        reports.append(dict(info,results=results))
    return dict(summary(room,book),book_id=book.id,code=room.code,members=list(members.values()),
                taught=room.taught,lessons=list(lessons.values()),tasks=reports,
                goals=[dict(goal=g,**stats) for g,stats in goals.items()])


@router.get('/classes/{key}/preview')
def preview(key:int,lesson:str,activity:Activity,resource_key:str,revision:str,user=teacher,db=database):
    room=require(db.get(Classroom,key))
    require(room.owner==user.id and require(db.get(CurriculumLesson,lesson)).unit.book_id==room.book_id)
    item=require(published(db,[lesson]).get((lesson,activity,resource_key)))
    require(digest(item)==revision,'تغيّر المحتوى، حدّث الصفحة',409)
    return item


def remove(db,member):
    tasks=select(Task.id).where(Task.room==member.room)
    # Retain the submission privately. Joining the class again must not reactivate it.
    db.execute(update(Recipient).where(
        Recipient.learner == member.learner, Recipient.task.in_(tasks),
        Recipient.revoked_at.is_(None),
    ).values(revoked_at=datetime.now(timezone.utc)).execution_options(synchronize_session="fetch"))
    db.delete(member)


@router.post('/classes/{key}/manage')
def manage(key:int,data:Change,user=teacher,db=database):
    room=room_for(db,key,user.id)
    book=db.get(CurriculumBook,room.book_id)
    action=data.action
    require(not room.archived or action=='restore','الشعبة مؤرشفة',409)
    if action in ('rotate','archive','restore'):
        room.archived=action=='archive'
        room.code=token_hex(8)
        db.execute(delete(Member).where(Member.room==key,Member.approved.is_(False)))
    elif action in ('taught','undo'):
        lesson=require(db.get(CurriculumLesson,data.lesson))
        require(lesson.unit.book_id==room.book_id)
        room.taught=sorted((set(room.taught)-{lesson.id}) | ({lesson.id} if action=='taught' else set()))
    else:
        require(data.learner,'حدّد الطالب',422)
        member=require(db.get(Member,(key,data.learner)))
        if action=='remove':
            remove(db,member)
        else:
            require(eligible(db.get(StudentProfile,member.learner),book),'الصف أو المسار غير متوافق',409)
            require(member.approved or action=='approve','يلزم قبول الطالب أولًا',409)
            member.approved=True
            member.team=data.team
    audit(db, user, 'class.' + action, key)
    db.commit()
    return {'ok':True}


@router.post('/classes/{key}/tasks',status_code=201)
def assign(key:int,data:Assignment,user=teacher,db=database):
    room=room_for(db,key,user.id)
    require(not room.archived,'الشعبة مؤرشفة',409)
    require(data.due>=datetime.now(LOCAL).date(),'تاريخ التسليم مضى',422)
    lesson=require(db.get(CurriculumLesson,data.lesson))
    require(lesson.unit.book_id==room.book_id)
    item=require(published(db,[data.lesson]).get((data.lesson,data.activity,data.resource_key)))
    require(digest(item)==data.revision,'تغيّر المحتوى، حدّث الصفحة',409)
    members=roster(db,room,lesson.unit.book)
    require(all(i in members and members[i]['approved'] and members[i]['eligible'] for i in data.learners),
            'تحقق من قائمة الطلاب المقبولين',422)
    task=Task(room=key,title=item['title'],created=datetime.now(timezone.utc),**data.model_dump(exclude={'learners'}))
    db.add(task)
    db.flush()
    db.add_all(Recipient(task=task.id,learner=i) for i in data.learners)
    audit(db, user, 'class.assign', task.id)
    db.commit()
    return {'id':task.id}


@router.post('/classes/{key}/cancel/{task_id}')
def cancel(key:int,task_id:int,user=teacher,db=database):
    room_for(db,key,user.id)
    task=require(db.get(Task,task_id))
    require(task.room==key)
    task.cancelled=True
    audit(db, user, 'class.cancel', task_id)
    db.commit()
    return {'ok':True}


@router.post('/join/{step}')
def join(step:Literal['preview','request'],data:Join,user=student,db=database):
    room=require(db.scalar(select(Classroom).where(Classroom.code==data.code.lower(),
                         Classroom.archived.is_(False)).with_for_update()),'الرمز غير صالح')
    book=db.get(CurriculumBook,room.book_id)
    require(eligible(db.get(StudentProfile,user.id),book),'الشعبة لا تتطابق مع صفك أو مسارك',403)
    info=dict(summary(room,book),teacher=db.get(User,room.owner).full_name)
    if step=='request' and not db.get(Member,(room.id,user.id)):
        db.add(Member(room=room.id,learner=user.id))
        audit(db, user, 'class.join', room.id)
        db.commit()
    return info


@router.post('/leave/{key}')
def leave(key:int,user=student,db=database):
    room_for(db,key)
    remove(db,require(db.get(Member,(key,user.id))))
    audit(db, user, 'class.leave', key)
    db.commit()
    return {'ok':True}


def completion(db,task,uid):
    return db.scalar(select(ActivityAttempt).where(
        ActivityAttempt.student_id==uid,ActivityAttempt.lesson_id==task.lesson,
        ActivityAttempt.activity==task.activity,ActivityAttempt.resource_key==task.resource_key,
        ActivityAttempt.content_revision==task.revision,ActivityAttempt.status=='completed',
        ActivityAttempt.completed_at>=task.created
    ).order_by(ActivityAttempt.completed_at.desc()).limit(1))


def learner_view(db,uid,can_submit):
    profile=db.get(StudentProfile,uid)
    rooms=[]
    tasks=[]
    for m,room,book,owner in db.execute(select(Member,Classroom,CurriculumBook,User)
            .join(Classroom,Classroom.id==Member.room).join(CurriculumBook,Classroom.book_id==CurriculumBook.id)
            .join(User,User.id==Classroom.owner).where(Member.learner==uid)):
        active=m.approved and not room.archived and eligible(profile,book)
        rooms.append(dict(summary(room,book),teacher=owner.full_name,approved=m.approved,active=active))
        if not active:
            continue
        rows=db.execute(select(Task,Recipient,CurriculumLesson).join(Recipient,Recipient.task==Task.id)
            .join(CurriculumLesson,CurriculumLesson.id==Task.lesson)
            .where(Task.room==room.id,Recipient.learner==uid,Recipient.revoked_at.is_(None),Task.cancelled.is_(False))).all()
        items=published(db,[t.lesson for t,r,l in rows]) if rows else {}
        for t,r,l in rows:
            info=task_info(t,items)
            attempt=completion(db,t,uid) if can_submit and info['available'] and not r.submitted else None
            tasks.append(dict(info,room=room.name,teacher=owner.full_name,book_id=book.id,unit_id=l.unit_id,
                              status=status(r,t,info['available']),result=r.result,submitted=r.submitted,
                              candidate=attempt.result if attempt else None,attempt=attempt.id if attempt else None))
    return dict(rooms=rooms,tasks=sorted(tasks,key=lambda t:(bool(t['submitted']),t['due'])))


@router.get('/mine')
def mine(user=student,db=database):
    return learner_view(db,user.id,True)


@router.get('/children/{child_id}')
def family(child_id:int,user=parent,db=database):
    owned_child(db,user.id,child_id)
    return learner_view(db,child_id,False)


class Send(Input):
    attempt: str


@router.post('/submit/{task_id}')
def submit(task_id:int,data:Send,user=student,db=database):
    room_id=require(db.scalar(select(Task.room).where(Task.id==task_id)))
    room=room_for(db,room_id)
    task=db.get(Task,task_id)
    rec=require(db.scalar(select(Recipient).where(
        Recipient.task == task.id, Recipient.learner == user.id, Recipient.revoked_at.is_(None)
    ).with_for_update()))
    member=require(db.get(Member,(room_id,user.id)))
    require(member.approved and eligible(db.get(StudentProfile,user.id),db.get(CurriculumBook,room.book_id)))
    require(not room.archived and task_info(task,published(db,[task.lesson]))['available'],'الواجب غير متاح',409)
    if not rec.submitted:
        attempt=completion(db,task,user.id)
        require(attempt and attempt.id==data.attempt,'أكمل النشاط بعد الإسناد ثم حدّث لوحة الطالب',409)
        rec.result={k:v for k,v in (attempt.result or {}).items() if k in ('kind','score','max_score')}
        rec.submitted=datetime.now(timezone.utc)
        audit(db, user, 'class.submit', task.id)
        db.commit()
    return {'ok':True}
