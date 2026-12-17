"""Read-only retrieval of audience-specific published lesson resources.

Never download attachments, transmit internal identifiers, or serialize answer keys.
"""
import re
from sqlalchemy import select
from fastapi import HTTPException
from app.cms.models import Content, PublishedResource
from app.games.models import TeacherGame
from app.repositories.lesson_resources import for_lesson
from app.ai.worksheet import clean, MENTION

LABELS = {
    "worksheet": "ورقة عمل", "class_activity": "نشاط صفي", "activity": "نشاط",
    "film": "فيديو", "story_video": "قصة", "game": "لعبة",
    "quiz": "اختبار", "plan": "دفتر تحضير",
}
PATTERNS = [
    ("worksheet", MENTION),
    ("class_activity", re.compile(r"نشاط\s*صفي|انشطة\s*صفية|أنشطة\s*صفية|class.activity", re.I)),
    ("plan", re.compile(r"تحضير|lesson\s*plan", re.I)),
    ("story_video", re.compile(r"قص[ةه]|قصص|story", re.I)),
    ("film", re.compile(r"فيديو|ف[ي]?لم|video|film", re.I)),
    ("game", re.compile(r"لعب[ةه]|العاب|ألعاب|مختبر|game|lab\b", re.I)),
    ("quiz", re.compile(r"اختبار|امتحان|امتحانات|quiz|exam", re.I)),
    ("activity", re.compile(r"نشاط|أنشطة|انشطة|activity", re.I)),
]
INVENTORY = re.compile(r"موارد|محتويات|محتوى الدرس|شو في|ايش في|ماذا يوجد|resources", re.I)


def allowed_kinds(role):
    return tuple(k for k in LABELS if k != ("game" if role == "teacher" else "plan"))


def requested_kind(message):
    return next((kind for kind, pattern in PATTERNS if pattern.search(message)), None)


def lesson_scope(role, parts):
    # Called only after resolve_context validates ownership and catalog relationships.
    start = {"student": 1, "parent": 4, "teacher": 4}[role]
    tail = parts[start:]
    if len(tail) not in (6, 8) or tail[::2][:3] != ["books", "units", "lessons"]:
        return None, None
    return tail[5], tail[7] if len(tail) == 8 and tail[6] == "activities" else None


def published_items(db, role, lesson_id, kind, key=None, limit=9):
    if kind not in allowed_kinds(role):
        return []
    resource_type = "teacher_" + kind if role == "teacher" else kind
    query = select(PublishedResource).join(Content, Content.id == PublishedResource.content_id).where(
        PublishedResource.lesson_id == lesson_id, PublishedResource.resource_type == resource_type,
        Content.status == "published", Content.module == kind)
    game_query = select(TeacherGame).where(TeacherGame.published_lesson_id == lesson_id,
        TeacherGame.published_payload.is_not(None))
    include_games = kind == "game" and role != "teacher"
    if key and key != "resource":
        game_key = key.startswith("teacher-game-")
        number = int(key.removeprefix("teacher-game-"))
        if number > 2147483647:
            raise HTTPException(404, "المورد غير منشور لهذا الدرس")
        if game_key:
            row = db.scalar(game_query.where(TeacherGame.id == number)) if include_games else None
            items = [row.published_payload] if row else []
        else:
            row = db.scalar(query.where(PublishedResource.content_id == number))
            items = [row.payload] if row else []
        if not items:
            raise HTTPException(404, "المورد غير منشور لهذا الدرس")
        return items
    items = [row.payload for row in db.scalars(query.order_by(PublishedResource.content_id).limit(limit))]
    if include_games and len(items) < limit:
        items.extend(row.published_payload for row in db.scalars(game_query.order_by(TeacherGame.id).limit(limit-len(items))))
    if key == "resource" and items:
        raise HTTPException(404, "اختر المورد المنشور من الصفحة")
    if not items and role != "teacher":
        default = next((r for r in for_lesson(lesson_id) if r["id"] == kind and not r.get("demo")), None)
        if default and (default.get("text") or default.get("url")):
            items = [{**default, "title": default.get("label")}]
    return items


def project_item(item, kind):
    title = clean(item.get("title"), 180)
    # Exams are metadata-only, even for teachers: no exam questions, body or answers.
    if kind == "quiz":
        return {"status": "assessment_metadata", "title": title}
    questions = item.get("questions") or []
    projected = []
    for index, question in enumerate(questions[:8], 1):
        if not isinstance(question, dict):
            continue
        prompt = clean(question.get("prompt"), 1000)
        if not prompt:
            continue
        options = question.get("options")
        projected.append({"number": index, "prompt": prompt,
            "options": [clean(v, 160) for v in options[:6]] if isinstance(options, list) else [],
            "has_image": bool(question.get("image_url"))})
    text = clean(item.get("text"), 4000)
    game = item.get("game") if kind == "game" and isinstance(item.get("game"), dict) else {}
    # Game solutions/items/simulation targets are excluded.
    instructions = clean(game.get("instructions"), 1000)
    result = {"status": "available" if text or projected or instructions else "attachment_only",
        "title": title, "learning_goal": clean(item.get("learning_goal") or game.get("learning_goal"), 500),
        "text": text, "questions": projected,
        "truncated": len(questions) > 8 or len(item.get("text") or "") > 4000,
        "has_attachments": bool(item.get("url") or item.get("attachments") or item.get("media"))}
    if game:
        result["game_kind"] = clean(game.get("kind"), 50)
        result["instructions"] = instructions
    return result


def resource_context(db, role, lesson_id, kind, key=None, message=""):
    items = published_items(db, role, lesson_id, kind, key)
    base = {"kind": kind, "label": LABELS[kind]}
    if not items:
        return {**base, "status": "not_published"}
    if len(items) > 1 and not key:
        # Teachers can choose by title in chat even when the page has no resource selector.
        matches = [item for item in items if len(clean(item.get("title"), 180)) >= 3
                   and clean(item.get("title"), 180).casefold() in message.casefold()]
        if len(matches) == 1 and len(items) < 9:
            items = matches
    if len(items) > 1:
        return {**base, "status": "choose_resource", "titles": [clean(item.get("title"), 180) for item in items[:8]], "more": len(items) > 8}
    return {**base, **project_item(items[0], kind)}


def inventory(db, role, lesson_id):
    result = []
    for kind in allowed_kinds(role):
        items = published_items(db, role, lesson_id, kind, limit=5)
        if items:
            result.append({"kind": kind, "label": LABELS[kind],
                "titles": [clean(item.get("title"), 180) for item in items[:4]], "more": len(items) > 4})
    return result
