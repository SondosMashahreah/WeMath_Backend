"""Published parent resources and optional recommendations for a linked child."""
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from app.models.learning import ParentChild, StudentProfile, AssessmentResult
from app.models.curriculum import CurriculumBook, CurriculumLesson, CurriculumUnit
from app.platform.models import PlatformEntry as Entry
from .catalog import PARENT_MODULES, MODULES, LEVELS
from .curriculum_scope import check_path, require


def snapshot(db, module, data):
    meta = {"grade": data.get("family_grade")}
    if module == "parent_lesson":
        path = data.get("library") or {}
        require(all(path.get(k) for k in ("book", "unit", "lesson")), "اختاري الكتاب والوحدة والدرس")
        check_path(db, path["book"], path["unit"], path["lesson"])
        book = db.get(CurriculumBook, path["book"])
        meta.update(grade=book.grade, track=book.classification_label, book=book.id,
                    period=book.period_label, unit=db.get(CurriculumUnit, path["unit"]).title,
                    lesson=db.get(CurriculumLesson, path["lesson"]).title, lesson_id=path["lesson"])
    if module == "parent_weekly":
        days = [s.strip() for s in data.get("week", [])]
        require(meta["grade"] and len(days) == 7 and all(days), "حددي الصف وأكملي أيام الأسبوع السبعة")
        meta.update(days=days, level=data["category"])
    else:
        kinds = {m["kind"] for m in data.get("media", [])}
        if module == "parent_video":
            require("video" in kinds or data.get("source_url"), "أرفقي فيديو أو رابط المشاهدة")
        require(kinds or data.get("source_url") or data.get("body"), "أضيفي محتوى أو رابطًا أو مرفقًا")
    return meta


def recommendation(db, child_id):
    results = db.scalars(select(AssessmentResult).where(AssessmentResult.student_id == child_id)
                         .order_by(AssessmentResult.recorded_at.desc(), AssessmentResult.id.desc()).limit(3)).all()
    if results:
        percent = sum(r.score / r.max_score for r in results) * 100 / len(results)
        return dict(count=len(results), percent=round(percent, 1),
                    level="support" if percent < 60 else "practice" if percent < 85 else "enrich")


def feed(db, parent_id, module, child_id, level, q, offset):
    if (module and module not in PARENT_MODULES) or (level and level not in LEVELS):
        raise HTTPException(422, "راجعي القسم والمستوى")
    meta = Entry.details["family"]
    filters = [Entry.section.in_([module] if module else PARENT_MODULES),
               Entry.published.is_(True), Entry.archived.is_(False), Entry.is_demo.is_(False)]
    suggested = None
    if child_id is not None:
        link = db.get(ParentChild, child_id)
        if not link or link.parent_id != parent_id:
            raise HTTPException(403, "الحساب غير مرتبط بك")
        child = db.get(StudentProfile, child_id)
        if child and child.grade:
            grade = meta["grade"].as_integer()
            filters.append(or_(grade.is_(None), grade == child.grade))
            if child.track:
                track = meta["track"].as_string()
                filters.append(or_(track.is_(None), track == "", track == child.track))
        if module == "parent_weekly":
            suggested = recommendation(db, child_id)
    if level:
        filters.extend([Entry.section == "parent_weekly", Entry.category == level])
    if q.strip():
        filters.append(or_(*(field.icontains(q.strip(), autoescape=True) for field in
                            (Entry.title, Entry.summary, Entry.body, meta["lesson"].as_string(),
                             meta["unit"].as_string()))))
    rows = db.scalars(select(Entry).where(*filters).order_by(
        Entry.published_at.desc(), Entry.id.desc()).offset(offset).limit(10))
    return dict(sections={k: MODULES[k]["label"] for k in PARENT_MODULES},
                levels=LEVELS, suggested=suggested,
                total=db.scalar(select(func.count()).select_from(Entry).where(*filters)),
                items=[dict(content_id=r.id, title=r.title, text=r.body, summary=r.summary,
                            url=r.source_url, module=r.section, questions=(r.activity or {}).get("questions", []),
                            media=(r.details or {}).get("media", []), family=(r.details or {}).get("family", {}),
                            attachments=(r.details or {}).get("attachments", [])) for r in rows])
