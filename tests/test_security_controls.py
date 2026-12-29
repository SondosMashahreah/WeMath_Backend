import io
import time
from zipfile import ZipFile
import pytest
from fastapi import HTTPException
from app.auth.password import hash_password, verify_password
from app.auth.recovery import Recovery
from app.auth.limits import consume
from app.cms.upload_policy import check_name, check_format, office_members_allowed
from app.models import User
from test_coverage import setup_account


def test_api_enforces_ownership_and_roles(client):
    student, _, sid = setup_account(client, "student")
    parent, _, _ = setup_account(client, "parent")
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/cms/accounts", headers=student).status_code == 403
    assert client.get("/api/parents/children", headers=student).status_code == 403
    assert client.get(f"/api/parents/children/{sid}/results", headers=parent).status_code == 404
    assert client.put(f"/api/parents/children/{sid}/password", headers=parent,
                      json={"password":"example-only-123"}).status_code == 404
    assert client.post("/api/cms/content/1/status", headers=student,
                       json={"version":1,"status":"archived"}).status_code == 403
    assert client.post("/api/auth/register", json=dict(role="admin", username="example",
                       password="example-only-123", full_name="Example")).status_code == 422


def test_browser_policy_and_redaction(client):
    resp = client.post("/api/auth/login", headers={"Origin":"https://other.invalid"}, json={})
    assert resp.status_code == 403 and "access-control-allow-origin" not in resp.headers
    resp = client.post("/api/auth/login", json={"password":"secret-placeholder"})
    assert resp.status_code == 422 and "secret-placeholder" not in resp.text
    assert resp.headers["cache-control"] == "no-store"
    assert resp.headers["x-content-type-options"] == "nosniff"
    from app.core.config import settings
    origin = settings.FRONTEND_URL
    preflight = client.options("/api/auth/me", headers={"Origin":origin,
        "Access-Control-Request-Method":"GET","Access-Control-Request-Headers":"Authorization"})
    assert preflight.headers["access-control-allow-origin"] == origin
    assert "access-control-allow-credentials" not in preflight.headers


def test_budget_persists_after_rollback(client):
    with client.db_sessions() as db:
        consume(db, "unit", "sample", 1, 600)
        db.rollback()
        with pytest.raises(HTTPException) as e:
            consume(db, "unit", "sample", 1, 600)
        assert e.value.status_code == 429 and int(e.value.headers["Retry-After"]) > 0
        consume(db, "unit", "another", 1, 600)


def test_assisted_recovery(client):
    admin, _, aid = setup_account(client)
    learner, _, sid = setup_account(client, "student")
    password = "fixture-password-11"
    encoded = hash_password(password)
    assert encoded.startswith("$argon2id$") and verify_password(password, encoded)
    with client.db_sessions() as db:
        db.get(User, aid).password_hash = encoded
        db.commit()
    def issue(target, h=admin):
        return client.post(f"/api/cms/accounts/{target}/recovery", headers=h,
                           json={"password":password, "version":0})
    def redeem(code):
        return client.post("/api/auth/recover", json={"code":code, "password":"changed-fixture-123"})
    assert issue(aid).status_code == 409
    assert issue(sid, learner).status_code == 403
    first = issue(sid).json()["code"]
    with client.db_sessions() as db:
        row = db.get(Recovery, sid)
        assert row.digest != first
        row.until = int(time.time()) - 1
        db.commit()
    assert redeem(first).status_code == 400
    replacement = issue(sid).json()["code"]
    code = issue(sid).json()["code"]
    assert redeem(replacement).status_code == 400
    assert redeem(code).status_code == 204
    assert redeem(code).status_code == 400
    assert client.get("/api/auth/me", headers=learner).status_code == 401
    login = client.post("/api/auth/login", json={"username":"student","password":"changed-fixture-123"})
    assert login.status_code == 200
    token = {"Authorization":"Bearer "+login.json()["access_token"]}
    assert client.post("/api/auth/logout", headers=token).status_code == 204
    assert client.get("/api/auth/me", headers=token).status_code == 401


def test_attachment_policy():
    check_name("تمرين ١.pdf")
    with pytest.raises(HTTPException):
        check_name("folder/file.pdf")
    with pytest.raises(HTTPException):
        check_format("lesson.pdf","image/png",b"")
    with pytest.raises(HTTPException):
        check_format("lesson.png","image/png",b"")
    with ZipFile(io.BytesIO(),"w") as z:
        z.writestr("word/document.xml","")
        assert office_members_allowed(z)
        z.writestr("word/activeX/part.bin","")
        assert not office_members_allowed(z)


def test_production_configuration(monkeypatch):
    from app.core.config import Settings
    from pydantic import ValidationError
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(ValidationError):
        Settings(FRONTEND_URL="http://localhost:5173")
    with pytest.raises(ValidationError):
        Settings(FRONTEND_URL="https://*.invalid")
    config = Settings(FRONTEND_URL="https://school.invalid/")
    assert config.production and config.FRONTEND_URL == "https://school.invalid"
    assert config.JWT_SECRET_KEY not in repr(config)


def test_login_routes_share_budget(client):
    from app.auth.limits import login_budget
    with client.db_sessions() as db:
        for _ in range(12):
            login_budget(db, "sample-budget")
    data = {"username":"SAMPLE-budget", "password":"fixture-value"}
    assert client.post("/api/auth/login", json=data).status_code == 429
    assert client.post("/api/auth/token", data=data).status_code == 429
    assert client.post("/api/platform/teachers/login", json=data).status_code == 429
