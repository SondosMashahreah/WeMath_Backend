from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from sqlalchemy import select
from test_activity_checkpoints import fixture, start, save
from test_cms import account
from test_family_learning import register, PASSWORD
from app.models import User, ParentChild, StudentProfile
from app.models.activity import TimedAttempt
from app.platform.notifications import mail_choice

P = "/api/privacy"
PROOF = {"password": PASSWORD}


def test_admin_queue_isolation_and_child_survives(client):
    admin = account(client, "administrator", True)
    parent, h = register(client, "guardian", "parent")
    kid, k = register(client, "learner")
    assert client.post("/api/parents/children/link", headers=h, json=dict(PROOF, username="learner")).status_code == 201
    assert client.post(P+"/deletion", headers=admin, json=PROOF).status_code == 403
    assert client.get(P+"/requests", headers=h).status_code == 403
    for _ in range(2):
        assert client.post(P+"/deletion", headers=h, json=PROOF).status_code == 200
    def pending():
        rows = client.get(P+"/requests", headers=admin).json()
        assert len(rows) == 1
        return P+"/requests/"+str(rows[0]["id"])
    path = pending()
    yes = dict(PROOF, decision="approve")
    assert client.post(path, headers=k, json=yes).status_code == 403
    assert client.post(P+"/cancel", headers=h).status_code == 200
    assert client.post(path, headers=admin, json=yes).status_code == 409
    client.post(P+"/deletion", headers=h, json=PROOF)
    assert client.post(pending(), headers=admin, json=dict(PROOF, decision="reject")).status_code == 200
    assert client.get(P+"/me", headers=h).json()["state"] == "privacy.rejected"
    client.post(P+"/deletion", headers=h, json=PROOF)
    path = pending()
    assert client.post(path, headers=admin, json=dict(yes, password="wrong")).status_code == 403
    assert client.post(path, headers=admin, json=yes).status_code == 200
    assert client.post(path, headers=admin, json=yes).status_code == 409
    assert client.get(P+"/me", headers=h).status_code == 401
    assert client.get(P+"/me", headers=k).status_code == 200
    with client.db_sessions() as db:
        u = db.get(User, parent["id"])
        assert not u.is_active and u.email is None and u.username != "guardian"
        assert db.get(ParentChild, kid["id"]) is None
        assert db.get(StudentProfile, kid["id"])


def test_private_export(client):
    kid, h = register(client, "learner")
    register(client, "different")
    assert client.post(P+"/export", headers=h, json={"password":"wrong"}).status_code == 403
    assert client.post(P+"/export", headers=h, json=dict(PROOF, user_id=2)).status_code == 422
    r = client.post(P+"/export", headers=h, json=PROOF)
    assert "no-store" in r.headers["cache-control"]
    assert r.json()["account"]["username"] == kid["username"]
    assert not any(word in r.text for word in ["password", "token", "different", "checkpoint"])
    assert client.put(P+"/mail", headers=h, json={"enabled":True}).status_code == 403


def test_mail_opt_in(client):
    u, h = register(client, "guardian", "parent")
    with client.db_sessions() as db:
        db.get(User, u["id"]).email = "private@example.org"
        db.commit()
    assert not client.get(P+"/me", headers=h).json()["subscribed"]
    for enabled in (True, False):
        assert client.put(P+"/mail", headers=h, json={"enabled":enabled}).json()["subscribed"] == enabled
        with client.db_sessions() as db:
            assert bool(db.scalar(select(User).where(mail_choice(User.id) == "privacy.mail_on"))) == enabled


def test_exam_private_until_submit(client):
    _, content, h = fixture(client, "quiz")
    path = "/api/ai/student/exam"
    assert not client.get(path, headers=h).json()["exam_locked"]
    row = start(client, h, content["id"], activity="quiz").json()
    with patch("app.ai.api.forward_chat", new_callable=AsyncMock) as provider:
        for endpoint in ("/api/ai/student/chat", "/api/ai/chat"):
            r = client.post(endpoint, headers=h, json={"message":"اشرح الجمع"})
            assert r.json()["exam_locked"] and r.json()["private_reply"]
        provider.assert_not_called()
    assert save(client, h, row, complete=True).json()["status"] == "completed"
    assert not client.get(path, headers=h).json()["exam_locked"]
    row = start(client, h, content["id"], activity="quiz", restart=True).json()
    with client.db_sessions() as db:
        db.add(TimedAttempt(attempt=row["id"], due=datetime.now(timezone.utc)-timedelta(seconds=1)))
        db.commit()
    assert not client.get(path, headers=h).json()["exam_locked"]


def test_worksheet_unlocked(client):
    _, content, h = fixture(client)
    assert start(client, h, content["id"]).status_code == 200
    assert not client.get("/api/ai/student/exam", headers=h).json()["exam_locked"]


def test_teacher_and_draft_settings(client, monkeypatch):
    from test_platform_expansion import register as teacher
    from app.models import Role
    with client.db_sessions() as db:
        if not db.scalar(select(Role).where(Role.name == "teacher")):
            db.add(Role(name="teacher"))
            db.commit()
    monkeypatch.delenv("WM_PRIVACY_OPERATOR", raising=False)
    assert client.get(P+"/policy").json()["draft"]
    h, _ = teacher(client)
    assert client.get(P+"/me", headers=h).json()["can_request"]
    data = client.post(P+"/export", headers=h, json={"password":"TeacherPassword123!"})
    assert data.json()["roles"] == ["teacher"]
    client.post("/api/platform/teachers/logout", headers=h)
    assert client.get(P+"/me", headers=h).status_code == 401


def test_private_text_not_forwarded(client):
    with patch("app.ai.api.openai_chat.configured", return_value=True), patch(
        "app.ai.api.openai_chat.answer", new_callable=AsyncMock, return_value={"reply":"ok"}
    ) as provider:
        text = "رقم الهوية 123456789 و 0591234567 و learner@example.org"
        r = client.post("/api/ai/chat", json={"message":text, "history":[{"role":"user","content":text}]})
        assert r.status_code == 200
        sent = str(provider.await_args.args[-2:])
        assert not any(value in sent for value in ["123456789","0591234567","learner@example.org"])
