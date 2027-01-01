"""Role boundaries: never send an unauthorized request to the AI provider."""
from sqlalchemy import select
from app.ai import api
from app.ai.roles import agent_prompt
import json
from app.ai.context import prompt_with_context
from app.auth.jwt import create_access_token
from app.models import Role, User, UserRole
from app.platform.auth import issue_session


def session(client, role):
    with client.db_sessions() as db:
        entry = db.scalar(select(Role).where(Role.name == role))
        if entry is None:
            entry = Role(name=role)
            db.add(entry)
            db.flush()
        user = User(username=f"ai_{role}", full_name="Test user", password_hash="not-a-real-password")
        db.add(user)
        db.flush()
        db.add(UserRole(user_id=user.id, role_id=entry.id))
        db.commit()
        token = issue_session(db, user)["access_token"] if role == "teacher" else create_access_token(str(user.id), user.token_version)
        return {"Authorization": f"Bearer {token}"}


def test_role_routes_and_spoofing(client, monkeypatch):
    calls = []

    async def provider(data, role, db, context=None):
        calls.append(role)
        return {"reply": "ok"}

    monkeypatch.setattr(api, "forward_chat", provider)
    roles = ("student", "parent", "teacher")
    headers = {role: session(client, role) for role in roles}
    payload = {"message": "Hello", "history": []}

    assert client.post("/api/ai/chat", json=payload).status_code == 200
    assert calls == ["visitor"]
    for target in roles:
        path = f"/api/ai/{target}/chat"
        assert client.post(path, json=payload).status_code == 401
        for caller in roles:
            before = len(calls)
            response = client.post(path, json=payload, headers=headers[caller])
            if caller == target:
                assert response.status_code == 200
                assert calls[-1] == target and len(calls) == before + 1
            else:
                assert response.status_code in (401, 403)
                assert len(calls) == before
    before = len(calls)
    response = client.post("/api/ai/chat", json={**payload, "agent_role": "teacher"})
    assert response.status_code == 422
    assert len(calls) == before
    assert client.post("/api/ai/chat", headers=headers["teacher"], json=payload).status_code == 200
    assert calls[-1] == "visitor"


def test_prompts_are_distinct_and_do_not_claim_private_access():
    roles = ("visitor", "student", "parent", "teacher")
    prompts = [agent_prompt(role) for role in roles]
    assert len(set(prompts)) == 4
    assert all("لا توجد أدوات حساب" in prompt for prompt in prompts)


def test_webhook_payload_is_server_owned(client, monkeypatch):
    import httpx
    from app.core.config import settings

    captured = []

    class Provider:
        def __init__(self, **_):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def post(self, url, json, headers):
            captured.append((json, headers))
            return httpx.Response(200, json={"reply": "ok"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(settings, "N8N_WEBHOOK_URL", "https://example.invalid/webhook")
    monkeypatch.setattr(settings, "N8N_WEBHOOK_SECRET", "test-secret")
    monkeypatch.setattr(api.httpx, "AsyncClient", Provider)
    response = client.post("/api/ai/student/chat", headers=session(client, "student"), json={"message": "Hello"})
    assert response.status_code == 200
    payload, headers = captured[0]
    assert json.loads(payload.pop("message")) == {"question": "Hello", "reference": {"page": "بوابة الطالب"}}
    assert payload == { "history": [], "agent_role": "student", "system_prompt": prompt_with_context(agent_prompt("student"), {"page": "بوابة الطالب"})}
    assert headers["X-WeMath-Secret"] == "test-secret"
