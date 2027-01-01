import json
from io import StringIO
import logging
import smtplib
from sqlalchemy import create_engine, text
from app.core import observability as obs
from app.core.config import settings
from test_cms import setup


def test_admin_only(client):
    admin, editor, *_ = setup(client)
    path = "/api/cms/observability"
    assert client.get(path).status_code in (401,403)
    assert client.get(path, headers=editor).status_code == 403
    response = client.get(path, headers=admin)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert {"requests","errors","alerts","cpu_pct","rss_mb","recent"} <= response.json().keys()


def test_no_private_values(client):
    output = StringIO()
    handler = logging.StreamHandler(output)
    obs._log.addHandler(handler)
    try:
        response = client.post("/api/auth/login?key=PRIVATE", json={"password":"PRIVATE"},
                               headers={"X-Request-ID":"PRIVATE","Authorization":"Bearer PRIVATE"})
        client.get("/never/PRIVATE")
    finally:
        obs._log.removeHandler(handler)
    rows = [json.loads(x) for x in output.getvalue().splitlines()]
    assert "PRIVATE" not in output.getvalue()
    assert rows[0]["request_id"] == response.headers["x-request-id"]
    assert rows[0]["route"] == "/api/auth/login" and rows[-1]["route"] == "unmatched"
    assert not obs.outgoing()


def test_signal(client):
    path = "/api/ops/client/script"
    origin = {"Origin":settings.FRONTEND_URL}
    assert client.post(path, headers=origin).status_code == 204
    assert client.post(path, headers=origin, content=b"private").status_code == 413
    assert client.post(path, headers={"Origin":"https://other.invalid"}).status_code == 403
    assert client.post("/api/ops/client/invalid", headers=origin).status_code == 422


def test_database_metrics():
    engine = create_engine("sqlite://")
    obs.instrument(engine)
    token = obs.begin("a"*32)
    try:
        assert obs.outgoing()["X-Client-Request-Id"] == "a"*32
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        assert obs.snapshot(engine)["queries"] >= 1
        assert obs._current.get()["queries"] == 1
    finally:
        obs.end(token)
        engine.dispose()


def test_alert_mail_is_optional_and_throttled(monkeypatch):
    messages = []
    class Fake:
        def __init__(self,*args,**kwargs): pass
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def starttls(self,context): pass
        def send_message(self,msg): messages.append(msg)
    monkeypatch.setattr(smtplib,"SMTP",Fake)
    monkeypatch.setattr(obs,"_last_alert",None)
    monkeypatch.setattr(obs,"snapshot",lambda engine: dict(errors=4, requests=4,queries=0,
        job_errors=0,rss_mb=None,cpu_pct=None,recent=["PRIVATE"]))
    monkeypatch.setenv("WM_ALERT_EMAIL","ops@example.invalid")
    monkeypatch.setenv("WM_ENV","staging")
    cfg=settings.model_copy(update={"SMTP_STARTTLS":True,"SMTP_USERNAME":None})
    obs.notify(None,cfg)
    assert not messages
    monkeypatch.setenv("WM_ENV","production")
    obs.notify(None,cfg)
    obs.notify(None,cfg)
    assert len(messages)==1 and "PRIVATE" not in str(messages[0])
