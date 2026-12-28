from fastapi import HTTPException
from app.models.curriculum import CurriculumBook, CurriculumLesson, CurriculumUnit


def require(ok, message):
    if not ok:
        raise HTTPException(422, message)


def check_path(db, book, unit, lesson):
    require(db.get(CurriculumBook, book), "اختاري كتاب الفصل")
    if unit:
        row = db.get(CurriculumUnit, unit)
        require(row and row.book_id == book, "الوحدة لا تنتمي للكتاب المختار")
    if lesson:
        row = db.get(CurriculumLesson, lesson)
        require(row and row.unit_id == unit, "الدرس لا ينتمي للوحدة المختارة")
