"""Curriculum-scoped student supplements. Only published snapshots are readable."""
from fastapi import HTTPException
from sqlalchemy import String, cast, literal, select
from app.models.curriculum import CurriculumBook, CurriculumLesson, CurriculumUnit
from app.models.learning import StudentProfile
from app.platform.models import PlatformEntry
from .models import PublishedMedia

from .catalog import KEY, LABELS, SCOPES, TYPES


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


def validate(db, data):
    cat = data.get("category")
    scope = SCOPES.get(cat)
    meta = data.get("library") or {}
    require(scope and meta.get("book"), "اختاري نوع المادة وكتاب الفصل")
    require(bool(meta.get("unit")) == (scope != "book"), "راجعي اختيار الوحدة")
    require(bool(meta.get("lesson")) == (scope == "lesson"), "راجعي اختيار الدرس")
    check_path(db, meta["book"], meta.get("unit"), meta.get("lesson"))
    files = data.get("media", [])
    kinds = {f["kind"] for f in files}
    require(data.get("body") or files or data.get("source_url"), "أضيفي محتوى أو ملفًا أو رابطًا")
    require("video" not in kinds, "ارفعي الفيديو في قسم الفيديو")
    require("audio" not in kinds or cat == "audio", "اختاري قسم المحتوى الصوتي لملفات MP3")
    require("html" not in kinds or cat == "map", "ملفات HTML مخصصة للخرائط التفاعلية")
    if cat == "textbook":
        require(any(f["kind"] == "document" and f.get("extension") == "pdf" for f in files), "أرفقي الكتاب بصيغة PDF")
    elif cat == "audio":
        require("audio" in kinds, "أرفقي ملف MP3")
    elif cat == "map":
        require(kinds & {"image", "html"} or data.get("source_url"), "أضيفي صورة أو خريطة تفاعلية")
    elif cat == "solution":
        require(meta.get("page") and meta.get("question"), "أدخلي رقم الصفحة والسؤال")
    elif cat == "past_exam":
        require(meta.get("year") and (meta.get("answer") or len(files) >= 2), "أضيفي سنة الامتحان والحل نصيًا أو كملف ثانٍ")
    elif cat == "dictionary":
        require(meta.get("english") and data.get("body"), "أدخلي المصطلح بالإنجليزية وتعريفه")
    elif cat in ("formula", "mistake"):
        require(meta.get("answer") and data.get("body"), "أدخلي القانون ومثاله أو الخطأ وتصحيحه")


def authorize(db, student_id, book_id):
    profile = db.get(StudentProfile, student_id)
    book = db.get(CurriculumBook, book_id)
    if not profile or not book or book.grade != profile.grade or (
        profile.track and book.classification_label and book.classification_label != profile.track
    ):
        raise HTTPException(403, "هذا الكتاب خارج صفك أو مسارك")


def published():
    return select(PlatformEntry).where(
        PlatformEntry.section == KEY, PlatformEntry.published.is_(True),
        PlatformEntry.archived.is_(False), PlatformEntry.is_demo.is_(False))


def listing(db, student_id, book, unit="", lesson=""):
    authorize(db, student_id, book)
    check_path(db, book, unit, lesson)
    meta = PlatformEntry.details["library"]
    query = published().where(
        meta["book"].as_string() == book,
        meta["unit"].as_string().in_(["", unit]),
        meta["lesson"].as_string().in_(["", lesson]),
    ).order_by(PlatformEntry.published_at.desc(), PlatformEntry.id)
    return [{"id": r.id, "category": r.category, "label": LABELS[r.category],
             "scope": SCOPES[r.category], "title": r.title, "summary": r.summary,
             "body": r.body, "url": r.source_url, "meta": r.details["library"],
             "media": r.details.get("media", []), "attachments": r.details.get("attachments", [])}
            for r in db.scalars(query) if r.category in TYPES]


def authorize_file(db, student_id, asset_id):
    query = published().join(PublishedMedia,
        PlatformEntry.id == literal("cms-") + cast(PublishedMedia.content_id, String)
    ).where(PublishedMedia.asset_id == asset_id)
    for row in db.scalars(query):
        try:
            authorize(db, student_id, row.details["library"]["book"])
        except HTTPException as error:
            if error.status_code != 403:
                raise
            continue
        return
    raise HTTPException(404, "الملف غير متاح")
