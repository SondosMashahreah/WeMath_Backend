from sqlalchemy import select
from app.cms.models import Workspace, Content, PublishedResource
from app.models import User
from app.models.learning import StudentProfile
from app.ai.worksheet import worksheet_context
from test_ai_roles import session


def test_only_published_matching_worksheet_and_no_answer_key(client):
    session(client, "student")
    with client.db_sessions() as db:
        uid = db.scalar(select(User.id).where(User.username == "ai_student"))
        ws = Workspace(name="test", modules=["worksheet"], team_type="students")
        db.add(ws); db.flush()
        row = Content(workspace_id=ws.id, module="worksheet", title="خواص الجمع", payload={}, status="published", author_id=uid)
        db.add(row); db.flush()
        db.add(PublishedResource(content_id=row.id, lesson_id="lesson1-1", resource_type="worksheet",
                  payload={"title": "خواص الجمع", "text": "اجمع 2 و 3", "questions": [{"prompt": "كم 2 + 3؟", "options": ["4", "5"], "correct": 1, "explanation": "secret answer"}]}))
        db.commit()
        detail = worksheet_context(db, "lesson1-1")
        assert detail["status"] == "available"
        assert detail["questions"][0]["prompt"] == "كم 2 + 3؟"
        assert "correct" not in detail["questions"][0] and "explanation" not in detail["questions"][0]
        assert worksheet_context(db, "lesson1-2")["status"] == "not_published"
        row.status = "draft"; db.commit()
        assert worksheet_context(db, "lesson1-1")["status"] == "not_published"


def test_worksheet_context_reaches_provider_and_rejects_other_lesson(client, monkeypatch):
    from app.ai import api
    auth = session(client, "student")
    with client.db_sessions() as db:
        uid = db.scalar(select(User.id).where(User.username == "ai_student"))
        db.add(StudentProfile(user_id=uid, grade=1))
        ws = Workspace(name="test", modules=["worksheet"], team_type="students")
        db.add(ws); db.flush()
        row = Content(workspace_id=ws.id, module="worksheet", title="ورقة 1", payload={}, status="published", author_id=uid)
        db.add(row); db.flush()
        key = str(row.id)
        db.add(PublishedResource(content_id=row.id, lesson_id="lesson1-1", resource_type="worksheet",
                  payload={"title": "ورقة 1", "text": "محتوى الورقة الفعلي"}))
        db.commit()
    captured = []
    async def provider(data, role, db, context):
        captured.append(context)
        return {"reply":"ok"}
    monkeypatch.setattr(api, "forward_chat", provider)
    base = "/student/books/book1/units/unit1/lessons/"
    assert client.post("/api/ai/student/chat", headers=auth, json={"message":"اشرحلي ورقة العمل", "context_path":base+"lesson1-1"}).status_code == 200
    assert captured[-1]["worksheet"]["text"] == "محتوى الورقة الفعلي"
    assert client.post("/api/ai/student/chat", headers=auth, json={"message":"اشرحلي", "context_path":base+"lesson1-1/activities/worksheet", "resource_key":key}).status_code == 200
    assert captured[-1]["worksheet"]["title"] == "ورقة 1"
    assert client.post("/api/ai/student/chat", headers=auth, json={"message":"اشرحلي", "context_path":base+"lesson1-2/activities/worksheet", "resource_key":key}).status_code == 404
