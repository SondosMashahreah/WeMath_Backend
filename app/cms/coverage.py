"""Count live student resources and manage explicit responsibility for each slot."""
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import Column, ForeignKey, Integer, String, Text, select
from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import require_roles
from app.db.base import Base
from app.db.database import get_db
from app.games.models import TeacherGame
from app.models.curriculum import CurriculumLesson
from .catalog import STUDENT_KINDS, effective_modules
from .models import Content, PublishedResource, Workspace
from .service import audit


class Assignment(Base):
    __tablename__ = 'cms_coverage_assignments'
    lesson = Column(Text, ForeignKey('wemath_curriculum.lessons.id', ondelete='CASCADE'), primary_key=True)
    kind = Column(String(30), primary_key=True)
    team = Column(Integer, ForeignKey('cms_workspaces.id', ondelete='CASCADE'), nullable=False, index=True)


class Slot(BaseModel):
    lesson: str = Field(min_length=1, max_length=512)
    kind: str
    previous: int | None


class Allocation(BaseModel):
    team: int | None
    slots: list[Slot] = Field(min_length=1, max_length=20000)


router = APIRouter(prefix='/api/cms/coverage', tags=['Content coverage'])
admin = require_roles('admin')


@router.get('')
def coverage(response: Response, user=Depends(admin), db=Depends(get_db)):
    response.headers['Cache-Control'] = 'private, no-store'
    cells = {}

    def slot(lesson, kind):
        return cells.setdefault((lesson, kind), dict(lesson=lesson, kind=kind, team=None,
                                                    published=[], drafts=[], games=0))

    # The current draft may target a different lesson from its live snapshot.
    for lesson, kind, cid, board in db.execute(
        select(PublishedResource.lesson_id, PublishedResource.resource_type,
               PublishedResource.content_id, Content.workspace_id)
        .join(Content, Content.id == PublishedResource.content_id)
        .where(PublishedResource.resource_type.in_(STUDENT_KINDS))
    ):
        slot(lesson, kind)['published'].append(dict(id=cid, board=board))

    for lesson in db.scalars(select(TeacherGame.published_lesson_id).where(
        TeacherGame.published_lesson_id.is_not(None), TeacherGame.published_payload.is_not(None)
    )):
        slot(lesson, 'game')['games'] += 1

    for lesson, kind, cid, status in db.execute(
        select(Content.payload['lesson_id'].as_string(), Content.module, Content.id, Content.status)
        .join(Workspace, Workspace.id == Content.workspace_id)
        .where(Content.module.in_(STUDENT_KINDS), Content.status.notin_(['archived', 'published']),
               Workspace.team_type.in_(['students', 'admin']),
               Content.payload['lesson_audience'].as_string().is_distinct_from('teachers'))
    ):
        if lesson:
            slot(lesson, kind)['drafts'].append(dict(id=cid, status=status))

    for a in db.scalars(select(Assignment)):
        slot(a.lesson, a.kind)['team'] = a.team
    return list(cells.values())


@router.post('')
def assign(data: Allocation, user=Depends(admin), db=Depends(get_db)):
    wanted = {(s.lesson, s.kind): s.previous for s in data.slots}
    kinds = {s.kind for s in data.slots}
    if len(wanted) != len(data.slots) or not kinds.issubset(STUDENT_KINDS):
        raise HTTPException(422, 'خانات غير صالحة أو مكررة')
    if data.team is not None:
        board = db.get(Workspace, data.team, with_for_update=True)
        if not (board and board.active and board.team_type == 'students'
                and kinds.issubset(effective_modules(board))):
            raise HTTPException(422, 'اختاري لوحة طلاب نشطة تملك صلاحية الأنواع المحددة')
    ids = {s.lesson for s in data.slots}
    lessons = db.scalars(select(CurriculumLesson.id).where(CurriculumLesson.id.in_(ids))
                         .order_by(CurriculumLesson.id).with_for_update()).all()
    if set(lessons) != ids:
        raise HTTPException(422, 'الدروس المحددة لم تعد متاحة')
    current = {(a.lesson, a.kind): a for a in db.scalars(
        select(Assignment).where(Assignment.lesson.in_(ids), Assignment.kind.in_(kinds)).with_for_update())}
    for key, expected in wanted.items():
        row = current.get(key)
        if (row.team if row else None) != expected:
            raise HTTPException(409, 'تغيّر الإسناد. حدّثي الخريطة وأعيدي الاختيار')
        if data.team is None:
            if row:
                db.delete(row)
        elif row:
            row.team = data.team
        else:
            db.add(Assignment(lesson=key[0], kind=key[1], team=data.team))
    audit(db, user, 'content.coverage', f'team={data.team}, slots={len(wanted)}')
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'حدّثي الخريطة وأعيدي المحاولة') from None
    return {'count': len(wanted)}
