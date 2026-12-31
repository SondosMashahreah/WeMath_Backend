from datetime import datetime, timezone
from app.activities.contracts import digest
from app.models.activity import ActivityAttempt
from app.models.learning import LessonProgress, AssessmentResult, ParentChild
from app.cms.models import PublishedResource
from app.ai.progress import wants_progress
from test_ai_context import provider, user_id, put_profile
from test_ai_roles import session
from test_ai_resources import add_resource, STUDENT
from sqlalchemy import select


def seed(client, uid):
    now = datetime.now(timezone.utc)
    with client.db_sessions() as db:
        key = add_resource(db, uid, "activity", "تدريب الجمع", text="جمع",
                           questions=[{"prompt":"كم 1+2","correct":0}])
        item = db.get(PublishedResource, int(key)).payload
        db.add(LessonProgress(student_id=uid, lesson_id="lesson1-1", status="completed", completed_at=now))
        db.add(LessonProgress(student_id=uid, lesson_id="lesson1-2", status="started"))
        db.add(ActivityAttempt(id="attempt-1", student_id=uid, lesson_id="lesson1-1", activity="activity",
            resource_key=key, content_revision=digest(item), request_key="request-1", title="تدريب الجمع",
            status="completed", started_at=now, updated_at=now, completed_at=now,
            checkpoint={"answers":{"0":1}, "private":"do-not-forward"},
            result={"kind":"practice","score":1,"max_score":3,"mastery_assessed":False}))
        db.add(AssessmentResult(student_id=uid, assessment_key="private-test-key", title="تقييم الوحدة", score=8, max_score=10))
        db.commit()


def send(client, role, auth, message, path):
    return client.post(f"/api/ai/{role}/chat", headers=auth, json={"message":message,"context_path":path})


def test_student_feedback_is_grounded_and_private(client, provider):
    auth = session(client,"student")
    uid = user_id(client,"student")
    put_profile(client,uid,1)
    seed(client,uid)
    response = send(client,"student",auth,"شو تقدمي وشو لازم أراجع؟",STUDENT)
    assert response.status_code == 200
    data = response.json()
    assert data["private_reply"] is True
    assert "1 من 2" in data["reply"] and "1 من 1" in data["reply"]
    assert "تدريب الجمع" in data["reply"] and "1 / 3" in data["reply"]
    assert "درس 2" in data["reply"] and "ليست قياساً مؤكداً" in data["reply"]
    assert "private" not in data["reply"]
    score = send(client,"student",auth,"شو علامتي؟",STUDENT).json()
    assert "8 / 10" in score["reply"] and "تقييم الوحدة" in score["reply"]
    lesson = send(client,"student",auth,"هل خلصت هاد الدرس؟",STUDENT).json()
    assert "الدرس الحالي «درس 1»: مكتمل" in lesson["reply"]
    assert not provider
    # Ordinary explanations still use the model, without personal report.
    assert send(client,"student",auth,"اشرحلي علامة الجمع",STUDENT).status_code == 200
    assert len(provider) == 1 and "8 / 10" not in provider[-1]["system_prompt"]


def test_parent_selects_owned_child_and_no_other_account_data(client, provider):
    student, parent = session(client,"student"), session(client,"parent")
    sid, pid = user_id(client,"student"), user_id(client,"parent")
    put_profile(client,sid,1)
    seed(client,sid)
    response = send(client,"parent",parent,"شو تقدم ابني؟","/parent")
    assert response.json()["private_reply"] is True and "افتح حساب الابن" in response.json()["reply"]
    path=f"/parent/children/{sid}/progress"
    assert send(client,"parent",parent,"شو تقدم ابني؟",path).status_code == 404
    with client.db_sessions() as db:
        db.add(ParentChild(parent_id=pid,child_id=sid,slot=1));db.commit()
    result=send(client,"parent",parent,"شو تقدم ابني؟",path)
    assert result.status_code == 200 and "1 من 2" in result.json()["reply"]
    assert "Test user" not in result.json()["reply"]
    assert send(client,"parent",student,"شو تقدم ابني؟",path).status_code == 403
    assert not provider


def test_no_record_is_not_a_zero_mastery_assessment(client, provider):
    auth=session(client,"student")
    uid=user_id(client,"student")
    result=send(client,"student",auth,"شو مستواي؟","/student/dashboard")
    assert "أكمل الصف" in result.json()["reply"]
    put_profile(client,uid,1)
    result=send(client,"student",auth,"شو مستواي؟","/student/dashboard").json()
    assert "لسه ما في نشاط" in result["reply"] and "لا توجد نتيجة تدريب" in result["reply"]
    assert not provider
    assert not wants_progress("اشرحلي خواص الجمع")
    assert not wants_progress("ما هي علامة الطرح؟")


def test_outdated_practice_not_used_for_review(client,provider):
    auth=session(client,"student")
    uid=user_id(client,"student")
    put_profile(client,uid,1)
    seed(client,uid)
    with client.db_sessions() as db:
        row=db.get(ActivityAttempt,"attempt-1")
        row.content_revision="old"
        db.commit()
    reply=send(client,"student",auth,"شو لازم أراجع؟",STUDENT).json()["reply"]
    assert "0 من 1" in reply and "1 / 3" not in reply
    assert not provider


def test_legacy_frontend_history_is_filtered_server_side(client,provider):
    auth=session(client,"student")
    resp=client.post("/api/ai/student/chat",headers=auth,json={
        "message":"اشرحلي الجمع","context_path":"/student",
        "history":[{"role":"user","content":"شو علامتي؟"},{"role":"assistant","content":"private 8 / 10"},
                   {"role":"user","content":"ما هو الجمع؟"},{"role":"assistant","content":"عملية حسابية"}]})
    assert resp.status_code==200
    assert provider[-1]["history"]==[{"role":"user","content":"ما هو الجمع؟"},{"role":"assistant","content":"عملية حسابية"}]
