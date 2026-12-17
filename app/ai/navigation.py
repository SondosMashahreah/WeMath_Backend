"""Resolve explicit named curriculum navigation using authorized catalog records."""
import re

from sqlalchemy import select, or_
from app.ai.context import resolve_context, segments, SAFE_ID
from app.models.curriculum import CurriculumBook, CurriculumUnit, CurriculumLesson
from app.models.learning import StudentProfile


def normalize(text):
    text = re.sub(r"[\u064b-\u065f\u0670ـ]", "", text)
    text = re.sub(r"[أإآ]", "ا", text).replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"\s+", " ", text).strip().casefold()


COMMAND = re.compile(
    r"^(?:(?:ممكن|لو سمحت) )?(?:افتح(?:لي)?|فرجيني|وديني(?: (?:علي|ع))?|"
    r"خذني(?: الي)?|روح(?: (?:علي|ع))?|اذهب الي|وين(?: بلاقي)?|اين)\s+"
    r"(?:ال)?(درس|وحده|كتاب)\s+(.+)$"
)


def named_target(message):
    match = COMMAND.fullmatch(normalize(message).rstrip("؟?!،. "))
    if not match or match[2] in ("الحالي", "الحاليه"):
        return None
    return match[1], match[2]


def safe_id(value):
    return isinstance(value, str) and value not in (".", "..") and bool(SAFE_ID.fullmatch(value))


def named_navigation_response(db, role, user, data):
    target = named_target(data.message)
    if not target:
        return None

    def finish(reply, options=None):
        db.rollback()
        return {"reply": reply, "private_reply": True, "navigation_options": options or []}

    requested, name = target
    if len(name) > 180:
        return finish("اكتب عنوان الدرس أو الوحدة بشكل أقصر.")
    context = resolve_context(role, data.context_path, db, user.id)
    parts = segments(data.context_path)
    grade = context.get("grade")
    track = None
    if role == "parent":
        if not context.get("child_selected"):
            return finish("اختار الابن أولاً من بوابة الأهل حتى أبحث في منهاجه.")
        child_id = int(parts[2])
        student = db.get(StudentProfile, child_id)
        track = student.track if student else None
        prefix = f"/parent/children/{child_id}/curriculum"
    elif role == "student":
        profile = db.get(StudentProfile, user.id)
        track = profile.track if profile else None
        prefix = "/student"
    elif role == "teacher":
        prefix = f"/teachers/curriculum/grades/{grade}"
    else:
        return None
    if not grade:
        return finish("اختار الصف من المنهاج أولاً." if role == "teacher" else "أكمل الصف الدراسي أولاً حتى أبحث في المنهاج الصحيح.")
    if role != "teacher" and grade in (11, 12) and not track:
        return finish("حدد المسار الدراسي أولاً حتى أبحث في المنهاج الصحيح.")

    # Fetch only the current grade's catalog metadata (never learning records).
    query = (
        select(CurriculumBook.id, CurriculumBook.title, CurriculumBook.period_label,
               CurriculumUnit.id, CurriculumUnit.title, CurriculumLesson.id, CurriculumLesson.title)
        .select_from(CurriculumBook)
        .outerjoin(CurriculumUnit, CurriculumUnit.book_id == CurriculumBook.id)
        .outerjoin(CurriculumLesson, CurriculumLesson.unit_id == CurriculumUnit.id)
        .where(CurriculumBook.grade == grade)
        .order_by(CurriculumBook.id, CurriculumUnit.position, CurriculumLesson.position)
    )
    if role != "teacher" and grade in (11, 12):
        query = query.where(or_(CurriculumBook.classification_label.is_(None), CurriculumBook.classification_label == track))
    # Build unique catalog entries and preserve context for duplicate titles.
    candidates = {}
    for bid, book, period, uid, unit, lid, lesson in db.execute(query):
        if not safe_id(bid):
            continue
        base = f"{prefix}/books/{bid}"
        candidates.setdefault(base, ("كتاب", book, period))
        if safe_id(uid):
            unit_path = f"{base}/units/{uid}"
            candidates.setdefault(unit_path, ("وحدة", unit, f"{book} – {period}"))
            if safe_id(lid):
                candidates.setdefault(f"{unit_path}/lessons/{lid}", ("درس", lesson, f"{unit} – {period}"))

    exact, partial = [], []
    for path, (kind, title, detail) in candidates.items():
        if not title:
            continue
        normalized = normalize(title)
        item = {"path": path, "label": f"{kind}: {title[:180]}", "detail": str(detail or "")[:220]}
        if name == normalized:
            exact.append(item)
        elif name in normalized and len(name) >= 3:
            partial.append(item)
    # An exact unit named "الأعداد الصحيحة" is more useful than guessing a
    # partially matching lesson. If there is more than one match, let the
    # user choose; preserve actual catalog type rather than the requested noun.
    matches = exact or partial
    if not matches:
        return finish("ما لقيت عنواناً مطابقاً في المنهاج المتاح إلك. جرّب اسم الدرس أو الوحدة كما يظهر في الكتاب.")
    if len(matches) == 1:
        return finish("لقيت هذا العنوان في المنهاج. اضغط عليه لفتحه.", matches)
    return finish("لقيت أكثر من عنوان مطابق. اختار المطلوب من النتائج التالية."
                  + (" اكتب عنواناً أدق إذا لم يظهر المطلوب." if len(matches) > 5 else ""), matches[:5])
