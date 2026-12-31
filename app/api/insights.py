"""On-demand reports. Notice keys are scoped to the viewer and subject."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, inspect
from app.activities.contracts import digest
from app.activities.dashboard import learning_dashboard
from app.activities.family_report import local_time, LOCAL
from app.api.studio import learner_view, published, task_info
from app.auth.dependencies import require_roles, oauth2_scheme
from app.auth.jwt import decode_access_token
from app.db.database import get_db
from app.models import User, ParentChild
from app.models.insights import StudentSignal, NoticeRead
from app.models.studio import Classroom, Member, Task, Recipient
from app.platform.auth import teacher_required
from app.services.family_service import owned_child

database = Depends(get_db)
student = Depends(require_roles('student'))
parent = Depends(require_roles('parent'))
teacher = Depends(teacher_required)


def ready(db=database):
    schema = inspect(db.connection())
    if not all(schema.has_table(t) for t in ('notice_reads','student_signals','studio_recipients')):
        raise HTTPException(503, 'يلزم تحديث قاعدة البيانات لتفعيل التنبيهات')


router = APIRouter(prefix='/api/insights', tags=['Learning insights'], dependencies=[Depends(ready)])


def now():
    return datetime.now(timezone.utc)


@router.post('/signal')
def heartbeat(user=student, db=database, token=Depends(oauth2_scheme)):
    claims = decode_access_token(token)
    if not claims:
        raise HTTPException(401, 'انتهت الجلسة')
    db.scalar(select(User.id).where(User.id==user.id).with_for_update())
    stamp = now()
    expires = min(stamp + timedelta(seconds=100), datetime.fromtimestamp(claims['exp'], timezone.utc))
    db.merge(StudentSignal(learner=user.id, version=user.token_version, seen=stamp, expires=expires))
    db.commit()
    return {'ok':True}


@router.get('/presence')
def presence(user=parent, db=database):
    stamp = now()
    rows = db.execute(select(User, StudentSignal).join(ParentChild, ParentChild.child_id==User.id)
                      .outerjoin(StudentSignal, StudentSignal.learner==User.id)
                      .where(ParentChild.parent_id==user.id))
    children = {}
    for child, signal in rows:
        ttl = 0
        if signal and child.is_active and child.token_version==signal.version:
            ttl = max(0, int((local_time(signal.expires)-stamp).total_seconds()))
        children[child.id] = {'seconds':ttl, 'last_signal':local_time(signal.seen) if signal else None}
    return children


class Read(BaseModel):
    keys: list[str] = Field(min_length=1, max_length=200)


def feed(db, viewer, subject, notices, weekly, tips, read):
    # Never accept a client-provided recipient, title or permission.
    indexed = {}
    for identity,kind,text,target in notices:
        key = digest([subject,identity])
        indexed[key] = dict(key=key,kind=kind,text=text,target=target)
    if read:
        db.scalar(select(User.id).where(User.id==viewer).with_for_update())
    seen = set(db.scalars(select(NoticeRead.key).where(NoticeRead.viewer==viewer,
                                                       NoticeRead.key.in_(list(indexed))))) if indexed else set()
    if read:
        requested = set(read.keys)
        if not requested.issubset(indexed):
            raise HTTPException(409,'تغيّرت التنبيهات، حدّث القائمة')
        db.add_all(NoticeRead(viewer=viewer,key=k,seen=now()) for k in requested-seen)
        db.commit()
        seen.update(requested)
    return {'weekly':weekly, 'tips':tips, 'notices':[dict(v,read=k in seen) for k,v in indexed.items()]}


def due_kind(due,today):
    delta = (due-today).days
    return 'overdue' if delta<0 else 'today' if delta==0 else 'tomorrow' if delta==1 else 'assigned'


def learner_feed(db, viewer, uid, role, read=None):
    report = learning_dashboard(db,uid,family_view='detail')
    tasks = learner_view(db,uid,False)['tasks']
    today = now().astimezone(LOCAL).date()
    notices, tips = [], []
    weekly = report['periods']['7']
    for period in weekly.values():
        period['submitted'] = sum(bool(t['submitted']) and period['start']<=local_time(t['submitted']).date()<=period['end'] for t in tasks)
    for task in tasks:
        title = task['room']+' · '+task['title']
        if task['submitted']:
            if local_time(task['submitted']).date()<today-timedelta(days=6):
                continue
            kind = 'submitted'
        elif not task['available']:
            kind = 'closed'
        else:
            kind = due_kind(task['due'],today)
        notices.append(([task['id'],kind,task['due'].isoformat()],kind,title+' · '+task['due'].isoformat(),
                        '#task-'+str(task['id'])))
    for e in report['history']:
        if e['kind']=='finish' and e['at'].date()>=today-timedelta(days=6):
            notices.append((['finish',e['resource_key'],e['at'].isoformat()],'finish',e['title'],
                            '#sd-achievements' if role=='student' else '#family-history'))
    if any(n[1] in ('overdue','today') for n in notices):
        tips.append('ابدأ بأقرب واجب مستحق وتحقّق من تأكيد التسليم بعد الإكمال.' if role=='student'
                    else 'راجعوا موعد الواجب معًا واتركوا وقتًا لإرساله بعد الحل.')
    if report['review']:
        e = report['review'][0]
        tips.append(('جرّب مثالًا أبسط ثم ارسم خطوات الحل في ' if role=='student' else
                     'اطلب من الطفل شرح خطوة واحدة بالرسم في ')+e['title']+' ('+str(e['score'])+' / '+str(e['maximum'])+').')
    elif report['successful']:
        tips.append('جرّبوا تطبيق الفكرة على مثال جديد من الحياة اليومية بعد النتيجة الكاملة في '+report['successful'][0]['title']+'.')
    elif report['last']:
        tips.append('خصّصوا دقائق لشرح الفكرة بكلماتكم من درس «'+report['last']['lesson']+'».')
    else:
        tips.append('ابدؤوا بدرس قصير من الكتاب ثم اختاروا نشاطًا واحدًا للتجربة.')
    return feed(db,viewer,[role,uid],notices,weekly,tips,read)


def teacher_feed(db, viewer, read=None):
    today = now().astimezone(LOCAL).date()
    weekly = {}
    for name,offset in [('current',0),('previous',7)]:
        end = today-timedelta(days=offset)
        weekly[name] = dict(start=end-timedelta(days=6),end=end,assigned=0,submitted=0,late=0)
    notices, tips = [], []
    rooms = {r.id:r.name for r in db.scalars(select(Classroom).where(
        Classroom.owner==viewer, Classroom.archived.is_(False)))}
    pending = defaultdict(list)
    for member in db.scalars(select(Member).where(Member.room.in_(rooms), Member.approved.is_(False))):
        pending[member.room].append(member.learner)
    for key,ids in pending.items():
        notices.append(([key,'requests',sorted(ids)],'requests',rooms[key]+' · '+str(len(ids)), '/teachers/classes/'+str(key)))
    tasks = list(db.scalars(select(Task).where(Task.room.in_(rooms),Task.cancelled.is_(False)).order_by(Task.due)))
    items = published(db,list({t.lesson for t in tasks})) if tasks else {}
    recipients = defaultdict(list)
    for r in db.scalars(select(Recipient).where(Recipient.revoked_at.is_(None), Recipient.task.in_([t.id for t in tasks]))):
        recipients[r.task].append(r)
    for task in tasks:
        target = '/teachers/classes/'+str(task.room)
        title = rooms[task.room]+' · '+task.title
        submitted, missing, review = [], 0, 0
        for period in weekly.values():
            if period['start']<=local_time(task.created).date()<=period['end']:
                period['assigned']+=1
        for r in recipients[task.id]:
            if not r.submitted:
                missing+=1
                continue
            day = local_time(r.submitted).date()
            for period in weekly.values():
                if period['start']<=day<=period['end']:
                    period['submitted']+=1
                    period['late']+=int(day>task.due)
            if day>=weekly['current']['start']:
                submitted.append(r.submitted.isoformat())
                result = r.result or {}
                if result.get('max_score') and result.get('score',0)<result['max_score']:
                    review+=1
        if submitted:
            notices.append(([task.id,'submitted',sorted(submitted)],'submitted',title+' · '+str(len(submitted)),target))
        if review:
            tips.append('راجع «'+(task.goal or task.title)+'» في '+rooms[task.room]+' مع '+str(review)+' من أصحاب التسليمات غير كاملة النقاط. جرّب مثالًا محلولًا ثم تدريبًا جديدًا.')
        if missing:
            kind = due_kind(task.due,today) if task_info(task,items)['available'] else 'closed'
            if kind!='assigned':
                notices.append(([task.id,kind,missing],kind,title+' · بانتظار '+str(missing)+' · '+task.due.isoformat(),target))
    if not tips and pending:
        tips.append('راجع طلبات الانضمام قبل تحديد مستلمي الواجب التالي.')
    return feed(db,viewer,['teacher',viewer],notices,weekly,tips,read)


@router.get('/student')
def personal(user=student, db=database):
    return learner_feed(db,user.id,user.id,'student')


@router.post('/student/read')
def mark_personal(data:Read,user=student, db=database):
    return learner_feed(db,user.id,user.id,'student',data)


@router.get('/children/{uid}')
def child_report(uid:int,user=parent, db=database):
    owned_child(db,user.id,uid)
    return learner_feed(db,user.id,uid,'parent')


@router.post('/children/{uid}/read')
def mark_child(uid:int,data:Read,user=parent, db=database):
    owned_child(db,user.id,uid)
    return learner_feed(db,user.id,uid,'parent',data)


@router.get('/teacher')
def staff(user=teacher, db=database):
    return teacher_feed(db,user.id)


@router.post('/teacher/read')
def mark_staff(data:Read,user=teacher, db=database):
    return teacher_feed(db,user.id,data)
