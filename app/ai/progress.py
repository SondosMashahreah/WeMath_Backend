"""Private, deterministic learning feedback. No account data goes to an LLM.

Use the same current-revision report as the student/parent dashboards. Completion
and practice marks are evidence of activity, not a diagnosis of mastery.
"""
import re
from sqlalchemy import select, inspect
from app.activities.dashboard import learning_dashboard
from app.ai.context import resolve_context, segments
from app.ai.resources import lesson_scope
from app.ai.adaptive import plan_intent, make_plan, plan_text
from app.models.learning import AssessmentResult, StudentProfile


def normalize(text):
    return re.sub(r"\s+", " ", re.sub(r"[أإآ]", "ا", text.replace("ى", "ي"))).strip().lower()


PROGRESS = re.compile(
    r"تقدم|تطوري|مستوا|مستوي|مستوى|انجاز|أنجز|انجز|خلصت|كملت|اكملت|"
    r"الدروس الي خلص|الدروس اللي خلص|كم درس|كم نشاط|قديش درست|كم درست|"
    r"نقاط ضعف|شو (?:لازم )?اراجع|ايش (?:لازم )?اراجع|ماذا اراجع|شو لازم احسن|"
    r"علامتي|علاماتي|علام[ةه] (?:الاختبار|ابني|ابنتي|التدريب)|كم علام|شو علام|ايش علام|درجتي|درجاتي|درجات ابن|نتيجتي|نتائجي|نتيجة ابن|نتايجي|"
    r"نتائج (?:ابن|طفل|اختبار|الاختبار|التدريب)|وين وصلت|وين وصل ابني|"
    r"what should i review|my progress|my score|my grades|learning progress|weakness",
    re.I,
)
SCORES = re.compile(r"علام|درج|نتيج|نتائج|نتايج|score|grade", re.I)
REVIEW = re.compile(r"اراجع|ضعف|احسن|مستوا|مستوي|مستوى|review|weakness", re.I)
CURRENT = re.compile(r"(?:هاد|هذا|هال|الحالي|هاي)\s*(?:ال)?درس|الدرس الحالي|this lesson", re.I)


def wants_progress(message):
    return plan_intent(message) or bool(PROGRESS.search(normalize(message)))


def title(value):
    return str(value or "").strip()[:180].replace("\n", " ")


def mark(item):
    return type(item.get("score")) is int and type(item.get("maximum")) is int and 0 <= item["score"] <= item["maximum"] and item["maximum"] > 0


def get_learning_report(db, student_id):
    profile = db.get(StudentProfile, student_id)
    if not profile or not profile.grade or profile.grade in (11, 12) and not profile.track:
        return None, "أكمل الصف والمسار الدراسي في الملف الدراسي أولاً حتى أقدر أعرض سجل التقدم الصحيح."
    if not inspect(db.connection()).has_table("activity_attempts"):
        return None, "سجل الأنشطة غير مهيأ حالياً. لا أستطيع إعطاء أرقام موثوقة للتقدم."
    return learning_dashboard(db, student_id, family_view="detail"), None


def learning_reply(db, student_id, message, current_lesson=None, *, parent=False):
    report, error = get_learning_report(db, student_id)
    if error:
        return error
    msg = normalize(message)
    lines = ["**من سجل WeMath الدراسي:**"]
    lessons, done = report["lessons"], report["lessons_completed"]
    published, completed = report["published"], report["completed"]
    lines.append(f"- الدروس المكتملة: {done} من {lessons}.")
    lines.append(f"- الأنشطة المنشورة المكتملة: {completed} من {published}.")
    if not lessons:
        lines.append("لا توجد دروس مسجلة لهذا الصف والمسار حالياً.")
    if report.get("last") is None:
        lines.append("لسه ما في نشاط تعليمي مسجل ضمن المنهاج الحالي.")
    units = report.get("units", [])
    all_items = [item for unit in units for item in unit.get("items", [])]
    if current_lesson and CURRENT.search(msg):
        item = next((item for item in all_items if item["id"] == current_lesson), None)
        if item:
            state = {"completed": "مكتمل", "started": "بدأ ولم يُسجّل إكماله", "new": "لم يُسجّل البدء به"}.get(item["status"], "غير معروف")
            lines.append(f"- الدرس الحالي «{title(item['title'])}»: {state}.")
    if SCORES.search(msg):
        # Formal results are not linked to a curriculum lesson in this schema.
        # Do not use them to infer a specific topic weakness.
        rows = db.execute(select(AssessmentResult.title, AssessmentResult.score, AssessmentResult.max_score)
            .where(AssessmentResult.student_id == student_id)
            .order_by(AssessmentResult.recorded_at.desc(), AssessmentResult.id.desc()).limit(3)).all()
        lines.append("**أحدث نتائج التقييم المسجلة في الحساب (قد تشمل صفوفاً سابقة):**")
        if rows:
            for label, score, maximum in rows:
                lines.append(f"- {title(label)}: {score} / {maximum}.")
        else:
            lines.append("- لا توجد نتائج تقييم رسمية مسجلة.")
        practice = [e for e in (report.get("review", []) + report.get("successful", [])) if mark(e)]
        if practice:
            lines.append("**أمثلة من نتائج التدريب في المنهاج الحالي:**")
            for e in practice[:3]:
                lines.append(f"- {title(e.get('title'))}: {e['score']} / {e['maximum']}.")
        else:
            lines.append("- لا توجد نتائج تدريب مصححة متاحة في التقرير الحالي.")
    if not SCORES.search(msg) or REVIEW.search(msg):
        review = [e for e in report.get("review", []) if mark(e) and e["score"] < e["maximum"]]
        if review:
            lines.append("**اقتراح للمراجعة بناءً على نتائج التدريب:**")
            for e in review[:3]:
                lines.append(f"- {title(e.get('lesson'))} – {title(e.get('title'))}: {e['score']} / {e['maximum']}.")
        else:
            lines.append("لا توجد نتيجة تدريب ناقصة في التقرير الحالي تكفي لتحديد موضوع يحتاج مراجعة.")
        # Prefer resuming an explicitly started lesson; otherwise follow catalog order.
        next_item = next((i for i in all_items if i["status"] == "started"), None)
        if next_item is None:
            next_item = next((i for i in all_items if i["status"] == "new"), None)
        if next_item:
            lines.append(f"**الخطوة التالية المقترحة:** {'ساعد ابنك على إكمال' if parent else 'ابدأ أو أكمل'} درس «{title(next_item['title'])}».")
        elif lessons:
            lines.append("كل دروس المنهاج الحالي مسجلة كمكتملة؛ يمكن اختيار درس للمراجعة.")
    lines.append("إكمال الدروس ودرجات التدريب مؤشرات للتقدم، وليست قياساً مؤكداً لإتقان الرياضيات.")
    return "\n".join(lines)


def private_progress_response(db, role, user, data):
    if role not in ("student", "parent") or not wants_progress(data.message):
        return None
    # Reuse the same server-owned route/grade/child validation as the normal agent.
    context = resolve_context(role, data.context_path, db, user.id)
    parts = segments(data.context_path)
    plan = None
    if role == "parent" and not context.get("child_selected"):
        reply = "افتح حساب الابن الذي تريد متابعة تقدمه أولاً، ثم اسألني من صفحته. لا أخلط بين سجلات الأبناء."
    else:
        student_id = user.id if role == "student" else int(parts[2])
        lesson_id, _ = lesson_scope(role, parts) if "lesson" in context else (None, None)
        if plan_intent(data.message):
            report, error = get_learning_report(db, student_id)
            if error:
                reply = error
            else:
                plan = make_plan(report, data.message, child_id=student_id if role == "parent" else None)
                reply = plan_text(plan)
        else:
            reply = learning_reply(db, student_id, data.message, lesson_id, parent=role == "parent")
    db.rollback()
    return {"reply": reply, "private_reply": True, **({"study_plan": plan} if plan is not None else {})}


def provider_history(history, role):
    """Defense in depth for old frontend tabs that did not honor private_reply."""
    if role not in ("student", "parent"):
        return history
    safe = []
    skip_answer = False
    for turn in history:
        if turn.role == "user":
            skip_answer = wants_progress(turn.content)
            if not skip_answer:
                safe.append(turn)
        elif not skip_answer:
            # The deterministic marker also protects a truncated/orphaned reply.
            if not turn.content.startswith("**من سجل WeMath الدراسي:**"):
                safe.append(turn)
        else:
            skip_answer = False
    return safe
