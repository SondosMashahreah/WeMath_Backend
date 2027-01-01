from app.core.observability import emit
from datetime import date, datetime, timezone
from fastapi import HTTPException
from sqlalchemy import select, delete
from app.models import CurriculumLesson, User
from app.platform.models import PlatformEntry
from app.platform.schemas import AssessmentContent
from app.services.auth_service import get_user_roles
from .catalog import FAMILY, TEACHER_LIBRARY, STUDENT_KINDS, MODULES, RESOURCE_LABELS, MAIN, effective_modules
from .models import Audit, Content, Membership, PublishedResource, Workspace, PublishedMedia, StaffProfile


def is_admin(db, user):
    return "admin" in get_user_roles(db, user.id)


def require_staff(db, user):
    if not set(get_user_roles(db, user.id)) & {"admin", "content_editor"}:
        raise HTTPException(403, "هذه اللوحة مخصصة لفريق إدارة المحتوى")


def staff_scope(db, user_id):
    profile = db.get(StaffProfile, user_id)
    if profile:
        return profile.team_type
    # Pre-profile editors belong to the same fallback group as the staff directory.
    return "other" if "content_editor" in get_user_roles(db, user_id) else None


def accessible_workspaces(db, user):
    if is_admin(db, user):
        return list(db.scalars(select(Workspace).order_by(Workspace.id)))
    scope = staff_scope(db, user.id)
    query = select(Workspace).join(Membership).where(
        Membership.user_id == user.id, Workspace.team_type != MAIN, Workspace.active.is_(True))
    if scope:
        query = query.where(Workspace.team_type == scope)
    return list(db.scalars(query.order_by(Workspace.id)))


def workspace_access(db, user, workspace_id, module=None, publish=False):
    workspace = db.get(Workspace, workspace_id)
    if workspace is None:
        raise HTTPException(404, "اللوحة غير موجودة")
    if not is_admin(db, user):
        scope = staff_scope(db, user.id)
        if (workspace.team_type == MAIN or not workspace.active
                or (scope and scope != workspace.team_type)
                or db.get(Membership, (workspace_id, user.id)) is None):
            raise HTTPException(403, "ليس لديك وصول إلى هذه اللوحة")
        if module and module not in effective_modules(workspace):
            raise HTTPException(403, "القسم غير مسموح في هذه اللوحة")
        if publish and not workspace.can_publish:
            raise HTTPException(403, "النشر والأرشفة يحتاجان موافقة الأدمن")
    return workspace


def content_access(db, user, content_id, lock=False):
    statement = select(Content).where(Content.id == content_id)
    row = db.scalar(statement.with_for_update() if lock else statement)
    if row is None or row.module not in MODULES:
        raise HTTPException(404, "المادة غير موجودة")
    workspace_access(db, user, row.workspace_id, row.module)
    return row


def check_version(row, version):
    if row.version != version:
        raise HTTPException(409, "عدّل شخص آخر هذا السجل؛ احتفظ بنسختك وأعد فتح السجل قبل المحاولة")


def audit(db, user, action, target):
    emit("audit_staged", group=action.partition(".")[0] if action.partition(".")[0] in {"account","auth","content","workspace","staff","quiz","media","family","class","game","teacher"} else "other")
    db.add(Audit(actor_id=user.id, action=action, target=str(target)))


def serialize(row):
    return {key: getattr(row, key) for key in ("id", "workspace_id", "module", "title", "payload", "status", "version", "author_id", "updated_at")}


def lesson_audience(workspace, module, requested):
    if module not in RESOURCE_LABELS:
        return None
    fixed = {"plan": "teachers", "class_activity": "teachers", "game": "students"}.get(module)
    audience = (fixed or requested or "students") if workspace.team_type == MAIN else workspace.team_type
    if audience not in ("students", "teachers") or (fixed and fixed != audience) or (requested and requested != audience):
        raise HTTPException(422, "الجمهور لا يتوافق مع نوع اللوحة أو المورد")
    return audience


def validate_publish(db, row):
    family_meta = None
    from .media import validate_media
    validate_media(db, row.workspace_id, row.module, row.payload, publishing=True)
    data = dict(row.payload)
    if data.get('game'):
        if row.module != 'game': raise HTTPException(422, 'قالب اللعبة خاص بقسم الألعاب')
        from app.games.schemas import Game
        try: data['game'] = Game.model_validate(data['game']).model_dump()
        except ValueError as error: raise HTTPException(422, str(error)) from None
    if not data.get("summary") and row.module not in RESOURCE_LABELS:
        data["summary"] = " ".join((data.get("body") or row.title).split())[:500]
    if row.module == 'competition_guide':
        if not data.get('media') or any(m['kind']!='document' or m.get('extension')!='pdf' for m in data['media']):
            raise HTTPException(422, 'أرفقي ملف الدليل بصيغة PDF')
    if row.module in ('competitions','competition_guide'):
        if data.get('category') == 'scientific' and not data.get('competition_key'):
            raise HTTPException(422, "اختاري المسابقة المحلية التي سيظهر الحدث في تقويمها")
        if data.get('category') != 'scientific':
            data['competition_key'] = None
    if row.module == 'initiatives':
        if any(asset['kind'] not in ('image', 'video') for asset in data.get('media', [])):
            raise HTTPException(422, "أرفقي صورة أو فيديو فقط")
        if data.get('questions') or data.get('attachments') or data.get('source_url'):
            raise HTTPException(422, "المبادرات وقصص النجاح تدعم النص والصور والفيديو فقط")
    if data.get("questions"):
        try:
            data["questions"] = AssessmentContent.model_validate({"questions": data["questions"], "instructions": ""}).model_dump()["questions"]
        except ValueError:
            raise HTTPException(422, "أكمل نص الأسئلة والخيارات والإجابات الصحيحة") from None
    if row.module in RESOURCE_LABELS:
        if not data.get("lesson_id") or not db.get(CurriculumLesson, data["lesson_id"]):
            raise HTTPException(422, "اختر درسًا موجودًا قبل النشر")
        if not data.get("game") and not data.get("questions") and not data.get("media") and not data.get("source_url") and not data.get("body") and not (row.module=="plan" and data.get("preparation")):
            raise HTTPException(422, "أضف نص المورد أو رابطه قبل النشر")
    else:
        if data.get("category") not in MODULES[row.module]["categories"]:
            raise HTTPException(422, "اختر تصنيفًا صحيحًا")
        if row.module in TEACHER_LIBRARY:
            from .teacher_library import validate_teacher
            validate_teacher(db, row.module, data)
        elif row.module in FAMILY:
            from .family import snapshot
            family_meta = snapshot(db, row.module, data)
        elif row.module == 'parent_quiz':
            if not data.get('questions'):
                raise HTTPException(422, 'أضف أسئلة للاختبار')
        elif row.module != 'competition_guide' and (not data.get("body") or not data.get("summary")):
            raise HTTPException(422, "أضيفي التفاصيل قبل النشر")
        if row.module in ("competitions", "workshops") and not data.get("event_date"):
            raise HTTPException(422, "موعد الورشة أو المسابقة مطلوب للنشر")
    if row.module == "worksheet":
        for question in data.get("questions", []):
            question.pop("points", None)
    row.payload = data
    return family_meta


def publish(db, row):
    family_meta = validate_publish(db, row)
    data = row.payload
    if row.module in RESOURCE_LABELS:
        workspace = db.get(Workspace, row.workspace_id)
        resource = db.get(PublishedResource, row.id)
        if resource is None:
            resource = PublishedResource(content_id=row.id)
            db.add(resource)
        audience = lesson_audience(workspace, row.module, data.get("lesson_audience"))
        # Keep audience on the publication snapshot, independent of later draft edits.
        resource.lesson_id = data["lesson_id"]
        resource.resource_type = ("teacher_" if audience == "teachers" else "") + row.module
        resource.payload = {"content_id": row.id, "title": row.title, "text": data["body"], "url": data["source_url"] or None,
                            "learning_goal": data.get("learning_goal", ""), "hints": data.get("hints", []), "completion_message": data.get("completion_message", ""), "attachments": data["attachments"], "questions": data["questions"], "media": data.get("media", []), "game": data.get("game")}
        if row.module in ('quiz','worksheet') and data.get('rules'):
            resource.payload = {**resource.payload, 'rules': data['rules']}
        if row.module == 'plan' and data.get('preparation'):
            resource.payload = {**resource.payload, 'preparation': data['preparation']}
    else:
        key = row.source_entry_id or f"cms-{row.id}"
        entry = db.get(PlatformEntry, key)
        if entry is None:
            entry = PlatformEntry(id=key, section=row.module)
            db.add(entry)
        entry.title, entry.summary, entry.body = row.title, data["summary"], data["body"]
        entry.category, entry.source_url = data["category"], data["source_url"] or None
        entry.event_date = date.fromisoformat(data["event_date"]) if data["event_date"] else None
        entry.archived, entry.published, entry.is_demo = False, True, False
        entry.activity = AssessmentContent.model_validate({"questions": data["questions"], "instructions": ""}).model_dump() if data.get("questions") else None
        entry.details = {key: data[key] for key in ("organizer", "audience", "location", "registration_start", "registration_end", "attachments", "results", "examples")}
        entry.details = {**entry.details, "media": data.get("media", []), "game": data.get("game")}
        if row.module in TEACHER_LIBRARY:
            entry.details = {**entry.details, "library": data["library"]}
        if row.module in ('competitions','competition_guide') and entry.category == 'scientific':
            entry.details = {**entry.details, 'competition_key': data.get('competition_key')}
        if family_meta is not None:
            entry.details = {**entry.details, "family": family_meta}
        entry.published_at = datetime.now(timezone.utc)

    from .media import publish_media
    publish_media(db, row)


def unpublish(db, row):
    db.execute(delete(PublishedMedia).where(PublishedMedia.content_id == row.id))
    resource = db.get(PublishedResource, row.id)
    if resource:
        db.delete(resource)
    entry = db.get(PlatformEntry, row.source_entry_id or f"cms-{row.id}")
    if entry:
        entry.published = False


def live_resources(db, lesson_id, defaults):
    rows = db.scalars(select(PublishedResource).where(PublishedResource.resource_type.in_(STUDENT_KINDS), PublishedResource.lesson_id == lesson_id).order_by(PublishedResource.content_id)).all()
    grouped = {}
    for row in rows:
        grouped.setdefault(row.resource_type, []).append(row.payload)
    from app.games.models import TeacherGame
    for game in db.scalars(select(TeacherGame).where(TeacherGame.published_lesson_id == lesson_id, TeacherGame.published_payload.is_not(None)).order_by(TeacherGame.id)):
        grouped.setdefault('game', []).append(game.published_payload)
    return [{**resource, "demo": False, "text": "", "url": None, "items": grouped[resource["id"]]} if resource["id"] in grouped else resource for resource in defaults if resource["id"] != "class_activity"]
