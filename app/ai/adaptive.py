"""Bounded, rule-based adaptive study sessions derived from authorized reports."""
import re
from fractions import Fraction
from app.ai.context import SAFE_ID

PLAN_INTENT = re.compile(
    r"خط[ةه]\s*(?:دراسي[ةه]|تعلم|تعليمي[ةه]|مراجع[ةه]|مذاكر[ةه]|دراس[ةه]|اليوم|لي|لابني|لابنتي)|"
    r"مسار\s*(?:تعلم|تعليمي)|برنامج\s*(?:دراس[ةه]|دراسي|مراجع[ةه])|"
    r"جدول\s*(?:دراس[ةه]|دراسي|مراجع[ةه]|مذاكر[ةه])|"
    r"(?:اعمل(?:لي|يلي)?|جهز(?:لي)?|حط(?:لي)?)\s*خط[ةه]|"
    r"خطتي|(?:عدل|غير|حدث|جدد)\s*(?:ال)?خط[ةه]|study\s+(?:plan|schedule)|learning\s+plan|revision\s+plan", re.I)
DURATION = re.compile(r"(?<!\d)(\d{1,3})\s*(?:دقيق[ةه]|دقائق|دقيقه|minutes?|mins?)(?!\w)", re.I)


def plan_intent(message):
    text = re.sub(r"[أإآ]", "ا", message).replace("ى", "ي")
    return bool(PLAN_INTENT.search(text))


def time_budget(message):
    match = DURATION.search(message)
    minutes = int(match.group(1)) if match else 30 if re.search(r"نص\s*ساع[ةه]|نصف\s*ساع[ةه]|half an hour", message, re.I) else 20
    return max(5, min(60, minutes))


def safe_segment(value):
    return isinstance(value, str) and value not in (".", "..") and SAFE_ID.fullmatch(value)


def label(value):
    return str(value or "").strip().replace("\n", " ")[:180]


def valid_mark(event):
    score, maximum = event.get("score"), event.get("maximum")
    return type(score) is int and type(maximum) is int and 0 <= score < maximum


def make_plan(report, message, *, child_id=None):
    """Return at most three distinct lessons; no invented content or mastery scores.

    Prioritize current-revision practice review, then resume a started lesson,
    then begin unvisited lessons in curriculum order. Recalculate on every request.
    """
    catalog = {}
    for unit in report.get("units", []):
        for item in unit.get("items", []):
            lesson_id, unit_id, book_id = item.get("id"), unit.get("id"), unit.get("book_id")
            if all(safe_segment(v) for v in (book_id, unit_id, lesson_id)):
                catalog[lesson_id] = (item, unit_id, book_id)
    prefix = "/student" if child_id is None else f"/parent/children/{child_id}/curriculum"
    chosen, seen = [], set()

    def add(lesson_id, kind, reason, instruction):
        if lesson_id in seen or lesson_id not in catalog:
            return
        item, unit_id, book_id = catalog[lesson_id]
        chosen.append({"kind": kind, "title": label(item.get("title")),
            "reason": reason, "instruction": instruction,
            "path": f"{prefix}/books/{book_id}/units/{unit_id}/lessons/{lesson_id}"})
        seen.add(lesson_id)

    # Report includes latest valid practice per resource, not obsolete revisions.
    # Rank only the bounded set returned by the existing family report.
    review = sorted((e for e in report.get("review", []) if valid_mark(e)),
                    key=lambda e: Fraction(e["score"], e["maximum"]))
    for event in review:
        if event.get("lesson_id") not in catalog:
            continue
        add(event["lesson_id"], "review", f"آخر نتيجة تدريب متاحة: {event['score']} / {event['maximum']}.",
            f"راجع فكرة الدرس ثم أعد محاولة «{label(event.get('title'))}» إن كانت متاحة.")
    # A session should balance review with progression: one review first, then
    # one started/new lesson, before a second review if the time permits.
    first = chosen[:1]
    remaining_reviews = chosen[1:]
    chosen[:] = first
    seen = {step["path"].rsplit("/", 1)[-1] for step in first}

    for status, kind, reason, instruction in (
        ("started", "resume", "سُجّل بدء هذا الدرس ولم يُسجّل إكماله.", "أكمل الجزء المتبقي وحاول تمرينًا واحدًا."),
        ("new", "new", "لم يُسجّل بدء هذا الدرس.", "اقرأ فكرة الدرس وجرب مثالًا أو نشاطًا منشورًا."),
    ):
        for lesson_id, (item, _, _) in catalog.items():
            if item.get("status") == status and lesson_id not in seen:
                add(lesson_id, kind, reason, instruction)
                break
        if len(chosen) >= 2:
            break

    for step in remaining_reviews:
        lesson_id = step["path"].rsplit("/", 1)[-1]
        if lesson_id not in seen:
            chosen.append(step)
            seen.add(lesson_id)

    for status, kind, reason, instruction in (
        ("started", "resume", "سُجّل بدء هذا الدرس ولم يُسجّل إكماله.", "أكمل الجزء المتبقي."),
        ("new", "new", "لم يُسجّل بدء هذا الدرس.", "ابدأ التعلم وحاول مثالًا بسيطًا."),
        ("completed", "refresh", "الدرس مسجل كمكتمل؛ المراجعة لا تعني وجود ضعف.", "استرجع الفكرة وحل مثالًا للتأكد من فهمك."),
    ):
        for lesson_id, (item, _, _) in catalog.items():
            if len(chosen) >= 3:
                break
            if item.get("status") == status:
                add(lesson_id, kind, reason, instruction)
        if len(chosen) >= 3:
            break
    budget = time_budget(message)
    steps = chosen[:min(3, budget // 5)]
    if not steps:
        return {"minutes": 0, "steps": []}
    base, extra = divmod(budget, len(steps))
    for i, step in enumerate(steps):
        step["minutes"] = base + (i < extra)
    return {"minutes": budget, "steps": steps}


def plan_text(plan):
    if not plan["steps"]:
        return "**من سجل WeMath الدراسي:** لا توجد دروس متاحة في المنهاج الحالي لبناء خطة."
    lines = [f"**من سجل WeMath الدراسي:** خطة مقترحة لمدة {plan['minutes']} دقيقة."]
    names = {"review": "مراجعة", "resume": "إكمال", "new": "بداية جديدة", "refresh": "تثبيت الفهم"}
    for step in plan["steps"]:
        lines.extend([f"- {names[step['kind']]}: {step['title']} ({step['minutes']} دقيقة).",
                      step["reason"], step["instruction"]])
    lines.append("الخطة تقديرية وتتجدد حسب التقدم المسجل؛ ليست اختبار إتقان.")
    return "\n".join(lines)
