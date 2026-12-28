"""Teacher-only curriculum materials, read from published snapshots."""
from sqlalchemy import String, cast, literal, select
from app.models.curriculum import CurriculumBook
from app.platform.models import PlatformEntry
from .catalog import TEACHER_LIBRARY
from .models import PublishedMedia
from .curriculum_scope import check_path, require


def validate_teacher(db, module, data):
    meta = data.get("library") or {}
    level = data["category"]
    require(level in TEACHER_LIBRARY[module][1] and meta.get("book"), "اختاري نطاق المادة والكتاب")
    require(bool(meta.get("unit")) == (level in ("unit", "lesson")), "راجعي الوحدة المختارة")
    require(bool(meta.get("lesson")) == (level == "lesson"), "راجعي الدرس المختار")
    check_path(db, meta["book"], meta.get("unit"), meta.get("lesson"))
    files = data.get("media", [])
    require(all(f["kind"] in ("image", "document") for f in files), "أرفقي صورة أو مستندًا")
    require(files or data.get("body") or data.get("source_url"), "أضيفي نصًا أو ملفًا أو رابطًا")
    if module == "t_slides":
        require(data.get("source_url") or any(f.get("extension") == "pptx" for f in files),
                "أرفقي عرض PPTX أو رابط العرض")


def published():
    return select(PlatformEntry).where(
        PlatformEntry.section.in_(TEACHER_LIBRARY), PlatformEntry.published.is_(True),
        PlatformEntry.archived.is_(False), PlatformEntry.is_demo.is_(False))


def listing(db, book, unit="", lesson=""):
    check_path(db, book, unit, lesson)
    current = db.get(CurriculumBook, book)
    same_track = select(CurriculumBook.id).where(
        CurriculumBook.grade == current.grade,
        CurriculumBook.classification_label == current.classification_label)
    meta = PlatformEntry.details["library"]
    source = meta["book"].as_string()
    query = published().where(
        (source == book) | ((PlatformEntry.category == "year") & source.in_(same_track)),
        meta["unit"].as_string().in_(["", unit]),
        meta["lesson"].as_string().in_(["", lesson]),
    ).order_by(PlatformEntry.published_at.desc(), PlatformEntry.id)
    return [dict(id=r.id, category=r.section, label=TEACHER_LIBRARY[r.section][0],
                 scope=r.category, title=r.title, summary=r.summary, body=r.body,
                 url=r.source_url, meta=r.details["library"], media=r.details.get("media", []),
                 attachments=r.details.get("attachments", [])) for r in db.scalars(query)]


def has_file(db, asset):
    return db.scalar(published().join(PublishedMedia,
        PlatformEntry.id == literal("cms-") + cast(PublishedMedia.content_id, String)
    ).where(PublishedMedia.asset_id == asset.id, PlatformEntry.section == asset.module).limit(1)) is not None
