"""Read-only student dashboard, derived from current published content and private attempts."""
from collections import defaultdict
from datetime import timezone
from fastapi import Depends, HTTPException
from sqlalchemy import select, inspect
from sqlalchemy.orm import defer
from app.activities.api import router, student, digest
from app.db.database import get_db
from app.models.activity import ActivityAttempt
from app.models.learning import StudentProfile, LessonProgress
from app.models.curriculum import CurriculumBook, CurriculumUnit, CurriculumLesson
from app.cms.catalog import STUDENT_KINDS
from app.cms.models import PublishedResource
from app.games.models import TeacherGame


@router.get('/dashboard')
def dashboard(user=Depends(student), db=Depends(get_db)):
    dashboard_data = learning_dashboard(db, user.id)
    if inspect(db.connection()).has_table('studio_recipients'):
        from app.models.studio import Classroom, Recipient, Task
        dashboard_data['assignments_available'] = bool(db.scalar(
            select(Recipient.task).join(Task, Task.id == Recipient.task)
            .join(Classroom, Classroom.id == Task.room)
            .where(Recipient.learner == user.id, Task.cancelled.is_(False),
                   Classroom.archived.is_(False), Classroom.book_id.in_(
                       [u['book_id'] for u in dashboard_data['units']])).limit(1)))
    return dashboard_data


def current_resources(db, context):
    published={}
    if context:
        for resource in db.scalars(select(PublishedResource).where(PublishedResource.resource_type.in_(STUDENT_KINDS), PublishedResource.lesson_id.in_(context)).order_by(PublishedResource.content_id)):
            published[(resource.lesson_id,resource.resource_type,str(resource.content_id))]=resource.payload
        for game in db.scalars(select(TeacherGame).options(defer(TeacherGame.game)).where(TeacherGame.published_lesson_id.in_(context),TeacherGame.published_payload.is_not(None)).order_by(TeacherGame.id)):
            if not game.published_payload:continue
            published[(game.published_lesson_id,'game',str(game.published_payload['content_id']))]=game.published_payload
    from app.repositories.lesson_resources import overrides, for_lesson
    present={(lesson,kind) for lesson,kind,_ in published}
    for lesson in set(context).intersection(overrides()):
        for group in for_lesson(lesson):
            kind=group['id']
            if (kind in STUDENT_KINDS and (lesson,kind) not in present and not group.get('demo')
                    and (group.get('text') or group.get('url'))):
                published[lesson,kind,'resource']=dict(group,content_id='resource',title=group['label'])
    return published


def completion_dates(published, attempts):
    """Every currently published item must have a completion for its current revision."""
    remaining=defaultdict(set)
    for key in published:
        remaining[key[0]].add(key)
    finished={}
    for row in attempts:
        key=row.lesson_id,row.activity,row.resource_key
        if row.status!='completed' or not row.completed_at or key not in remaining.get(row.lesson_id,()):
            continue
        if row.content_revision==digest(published[key]):
            remaining[row.lesson_id].remove(key)
            stamp=row.completed_at if row.completed_at.tzinfo else row.completed_at.replace(tzinfo=timezone.utc)
            finished[row.lesson_id]=max(finished.get(row.lesson_id,stamp),stamp)
    return {lesson:stamp for lesson,stamp in finished.items() if not remaining[lesson]}


def current_completions(db,student_id,lesson_ids):
    if not lesson_ids or not inspect(db.connection()).has_table('activity_attempts'):
        return {}
    published=current_resources(db, lesson_ids)
    rows=db.scalars(select(ActivityAttempt).options(defer(ActivityAttempt.checkpoint)).where(
        ActivityAttempt.student_id==student_id, ActivityAttempt.lesson_id.in_(lesson_ids),
        ActivityAttempt.status=='completed').order_by(ActivityAttempt.completed_at.desc()))
    return completion_dates(published,rows)


def learning_dashboard(db, student_id, *, family_view=None):
    profile=db.get(StudentProfile,student_id)
    if not profile or not profile.grade or profile.grade in (11,12) and not profile.track:
        raise HTTPException(409,'أكمل صفك ومسارك الدراسي أولًا')
    lessons=db.execute(select(CurriculumLesson,CurriculumUnit,CurriculumBook)
        .join(CurriculumUnit,CurriculumUnit.id==CurriculumLesson.unit_id)
        .join(CurriculumBook,CurriculumBook.id==CurriculumUnit.book_id)
        .where(CurriculumBook.grade==profile.grade)
        .order_by(CurriculumBook.id,CurriculumUnit.position,CurriculumLesson.position)).all()
    lessons=[(l,u,b) for l,u,b in lessons if not profile.track or not b.classification_label or b.classification_label==profile.track]
    context={l.id:(l,u,b) for l,u,b in lessons}
    published=current_resources(db, context)
    attempts=db.scalars(select(ActivityAttempt).options(defer(ActivityAttempt.checkpoint)).where(ActivityAttempt.student_id==student_id,ActivityAttempt.lesson_id.in_(context))
        .order_by(ActivityAttempt.started_at.desc(),ActivityAttempt.id.desc())).all() if context else []
    finished=completion_dates(published, attempts)
    latest={};achieved={};seconds=0;attempt_count=0
    for row in attempts:
        key=(row.lesson_id,row.activity,row.resource_key)
        if key not in published:continue
        latest.setdefault(key,row)
        if row.status=='completed' and row.content_revision==digest(published[key]):achieved.setdefault(key,row)
        seconds+=row.active_seconds;attempt_count+=1
    progress={p.lesson_id:p for p in db.scalars(select(LessonProgress).where(LessonProgress.student_id==student_id,LessonProgress.lesson_id.in_(context)))} if context else {}
    cards=[];achievements=[];counts=defaultdict(lambda:{'published':0,'completed':0});topics={}
    per_lesson=defaultdict(lambda:dict(published=0,completed=0))
    for key,item in published.items():
        lesson_id,kind,resource_key=key;l,u,b=context[lesson_id];row=latest.get(key)
        changed=bool(row and row.content_revision!=digest(item))
        status='updated' if changed else row.status if row else 'new'
        per_lesson[l.id]['published']+=1
        per_lesson[l.id]['completed']+=int(key in achieved)
        counts[u.id]['published']+=1
        if key in achieved:counts[u.id]['completed']+=1
        metadata=item.get('game') or item
        goal=metadata.get('learning_goal') or ''
        if goal:
            topic=topics.setdefault((lesson_id,goal),{'goal':goal,'lesson_title':l.title,'completed':0,'total':0})
            topic['total']+=1;topic['completed']+=key in achieved
        cards.append({'lesson_id':l.id,'lesson_title':l.title,'unit_id':u.id,'book_id':b.id,'activity':kind,'resource_key':resource_key,
            'title':item.get('title','نشاط'),'status':status,'updated_at':row.updated_at if row else None,
            'active_seconds':row.active_seconds if row and not changed else 0,
            'result':row.result if row and status=='completed' else None})
        if key in achieved:
            done=achieved[key]
            achievements.append({**cards[-1],'status':'completed','updated_at':done.updated_at,'result':done.result,'active_seconds':done.active_seconds})
    # Existing catalog order is the deterministic recommendation order; there are no assigned deadlines yet.
    order={lesson_id:i for i,lesson_id in enumerate(context)}
    cards.sort(key=lambda c:(order[c['lesson_id']],c['activity'],c['resource_key']))
    resume=sorted([c for c in cards if c['status'] in ('started','updated')],key=lambda c:c['updated_at'],reverse=True)
    completed=sorted(achievements,key=lambda c:c['updated_at'],reverse=True)
    units={}
    for l,u,b in lessons:
        unit=units.setdefault(u.id,{'id':u.id,'title':u.title,'book_id':b.id,'book_title':b.title,'period_label':b.period_label,'items':[],'lessons':0,'lessons_completed':0,**counts[u.id]})
        unit['items'].append({**per_lesson[l.id],'id':l.id,'title':l.title,'status':'completed' if l.id in finished else 'started' if l.id in progress else 'new'})
        unit['lessons']+=1
        unit['lessons_completed']+=l.id in finished
    if family_view:
        from app.activities.family_report import family_report
        return family_report(context, published, attempts, progress, list(units.values()),
                             list(topics.values()), seconds, family_view, finished)
    return {'grade':profile.grade,'track':profile.track,
        'summary':{'published':len(cards),'completed':len(completed),'in_progress':len(resume),'attempts':attempt_count,'active_seconds':seconds,
            'lessons':len(lessons),'lessons_completed':sum(u['lessons_completed'] for u in units.values())},
        'resume':resume[:6],'achievements':completed[:8],'suggested':[c for c in cards if c['status']=='new'][:6],
        'units':list(units.values()),'topics':list(topics.values())[:12],
        'mastery_assessed':False,'assignments_available':False}
