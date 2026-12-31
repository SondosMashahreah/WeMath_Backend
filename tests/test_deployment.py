import pytest
from app.core.config import settings
from ops import release, preflight


def test_version(client, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "a"*40)
    assert not client.app.debug
    assert client.get("/api/health").headers["X-WeMath-Revision"] == "a"*40
    monkeypatch.setenv("RENDER_GIT_COMMIT", "invalid")
    assert "X-WeMath-Revision" not in client.get("/api/health").headers


def test_target():
    cfg = settings.model_copy(update=dict(FRONTEND_URL="https://stage.example.org",
        DATABASE_URL="postgresql+psycopg://stage@db/test?sslmode=require"))
    env = dict(WM_ENV="staging", WM_PRODUCTION_PROJECT_REF="prodref", WM_EXPECTED_FRONTEND_HOST="stage.example.org",
               WM_DB_HOST="db", WM_DB_NAME="test", WM_DB_USER="stage")
    preflight.validate(env, cfg)
    for key in ("WM_DB_NAME", "WM_DB_USER", "WM_DB_HOST", "WM_EXPECTED_FRONTEND_HOST", "OPENAI_API_KEY", "RENDER_GIT_BRANCH"):
        with pytest.raises(SystemExit):
            preflight.validate({**env, key:"unexpected"}, cfg)


def test_stale(monkeypatch):
    monkeypatch.setattr(release, "fetch", lambda url: (b'{"success":true}', {"X-WeMath-Revision":"old"}))
    assert not release.ready("https://api.example.org", "api", "a"*40)
    with pytest.raises(SystemExit):
        release.deploy_hook("https://example.org/deploy/x?key=abc", "a"*40)


def test_positive_checks(monkeypatch):
    revision = "a"*40
    def fetch(url):
        if "wm-release.json" in url:
            return release.json.dumps({"revision": revision}).encode(), {}
        if url.endswith("/"):
            return b'<div id="root"></div><script src="/assets/file.js">', {}
        if url.endswith("catalog"):
            return b'{"books":[1]}', {}
        return b'{"success":true}', {"X-WeMath-Revision":revision}
    monkeypatch.setattr(release, "fetch", fetch)
    assert release.ready("https://example.org", "site", revision)
    assert not release.ready("https://example.org", "site", "b"*40)
    assert release.ready("https://example.org", "api", revision)
