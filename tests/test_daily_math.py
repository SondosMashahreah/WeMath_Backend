from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import pytest
from app.daily import api
from app.models import User, StudentProfile

BASE = "/api/daily/"
QUESTION = dict(prompt="3 + 4", options=["5","6","7","8"], answer=2,
                explanation="Count four more than three.", points=10, seconds=30)


@pytest.fixture
def game(client, monkeypatch):
    now = [datetime(2026, 12, 1, 21, 59, 50, tzinfo=timezone.utc)]
    monkeypatch.setattr(api, "clock", lambda: now[0])
    with client.db_sessions() as db:
        for n in (1, 2, 3):
            db.add(User(id=n, username=f"daily{n}", full_name="Student", password_hash="unused"))
        db.flush()
        db.add_all([StudentProfile(user_id=1, grade=7), StudentProfile(user_id=2, grade=8)])
        db.commit()
    client.app.dependency_overrides[api.admin] = lambda: SimpleNamespace(id=3)
    client.app.dependency_overrides[api.student] = lambda: SimpleNamespace(id=1)
    return client, now


def batch(*days, grade=7):
    return dict(grade=grade, month="2026-12-01", slots=[
        dict(day=f"2026-12-{d:02}", scheduled=True, version=0, question=QUESTION.copy()) for d in days])


def ref(d):
    return dict(day=f"2026-12-{d:02}", grade=7, version=1)


def test_calendar_boundaries_and_grade(game):
    c, now = game
    data = batch(*range(1,32))
    data["slots"][0]["scheduled"] = False
    assert len(c.put(BASE+"calendar", json=data).json()["slots"]) == 31
    assert c.get(BASE+"today").json()["state"] == "empty"
    assert c.put(BASE+"calendar",json=data).status_code == 409
    now[0] += timedelta(seconds=10)
    result = c.get(BASE+"today").json()
    assert result["day"] == "2026-12-02" and result["state"] == "ready"
    assert "prompt" not in result
    assert c.post(BASE+"start",json=ref(1)).status_code == 409
    c.app.dependency_overrides[api.student] = lambda: SimpleNamespace(id=2)
    assert c.get(BASE+"today").json()["state"] == "empty"
    assert c.post(BASE+"start",json=ref(2)).status_code == 409


def test_points_no_replay_and_streak(game):
    c, now = game
    assert c.put(BASE+"calendar",json=batch(1,2,4)).status_code == 200
    for day,streak,total in [(1,1,10),(2,2,20),(4,1,30)]:
        now[0] = now[0].replace(day=day)
        assert c.post(BASE+"submit",json=dict(ref(day),choice=2)).status_code == 409
        active = c.post(BASE+"start",json=ref(day)).json()
        assert "answer" not in active and "explanation" not in active and active["state"] == "active"
        result = c.post(BASE+"submit",json=dict(ref(day),choice=2)).json()
        assert result["total"] == total and result["streak"] == streak
        assert result["explanation"] == QUESTION["explanation"]
        replay = c.post(BASE+"submit",json=dict(ref(day),choice=0)).json()
        assert replay["choice"] == 2 and replay["total"] == total


def test_expiry_lock_and_no_timer(game):
    c, now = game
    data = batch(2,3)
    data["slots"][1]["question"]["seconds"] = None
    assert c.put(BASE+"calendar",json=data).status_code == 200
    now[0] += timedelta(seconds=15)
    active = c.post(BASE+"start",json=ref(2)).json()
    now[0] += timedelta(seconds=10)
    assert c.post(BASE+"start",json=ref(2)).json()["deadline"] == active["deadline"]
    data["slots"][0]["version"] = 1
    assert c.put(BASE+"calendar",json=data).status_code == 409
    now[0] += timedelta(seconds=20)
    late = c.post(BASE+"submit",json=dict(ref(2),choice=2)).json()
    assert late["state"] == "expired" and late["earned"] == 0 and late["answer"] == 2
    now[0] += timedelta(days=1)
    c.post(BASE+"start",json=ref(3))
    now[0] += timedelta(hours=6)
    wrong = c.post(BASE+"submit",json=dict(ref(3),choice=1)).json()
    assert wrong["state"] == "done" and wrong["earned"] == 0 and wrong["explanation"]


def test_invalid_month_is_atomic(game):
    c, _ = game
    for invalid in [batch(1,1), batch(1,2)]:
        if invalid["slots"][1]["day"] != invalid["slots"][0]["day"]:
            invalid["slots"][1]["question"]["options"] = ["a"]*4
        assert c.put(BASE+"calendar",json=invalid).status_code == 422
    assert c.get(BASE+"calendar?grade=7").json()["slots"] == []


def test_first_submission_is_final_and_wrong_breaks_streak(game):
    c, now = game
    c.put(BASE+"calendar",json=batch(1,2))
    c.post(BASE+"start",json=ref(1))
    c.post(BASE+"submit",json=dict(ref(1),choice=2))
    now[0] += timedelta(seconds=15)
    assert c.post(BASE+"start",json=ref(2)).json()["streak"] == 1
    c.post(BASE+"submit",json=dict(ref(2),choice=1))
    result = c.post(BASE+"submit",json=dict(ref(2),choice=2)).json()
    assert result["choice"] == 1 and result["streak"] == 0 and result["total"] == 10


def test_anonymous_is_not_allowed(client):
    for path in ("today", "calendar?grade=7"):
        assert client.get(BASE+path).status_code in (401, 403)
