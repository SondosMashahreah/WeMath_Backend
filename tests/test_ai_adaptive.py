from app.ai.adaptive import make_plan, time_budget, plan_intent
from app.models.learning import ParentChild, LessonProgress
from app.models.activity import ActivityAttempt
from test_ai_roles import session
from test_ai_context import provider, user_id, put_profile
from test_ai_progress import seed, send, STUDENT


def test_adaptive_private_plan_recalculates_after_completion(client, provider):
    auth = session(client,"student")
    sid = user_id(client,"student")
    put_profile(client,sid,1)
    seed(client,sid)
    res = send(client,"student",auth,"اعمللي خطة دراسة ٢٠ دقيقة",STUDENT)
    assert res.status_code == 200
    data = res.json()
    plan = data["study_plan"]
    assert data["private_reply"] is True and not provider
    assert plan["minutes"] == 20
    assert [s["kind"] for s in plan["steps"]] == ["review","resume"]
    assert plan["steps"][0]["path"] == STUDENT
    assert plan["steps"][1]["path"].endswith("/lesson1-2")
    assert sum(s["minutes"] for s in plan["steps"]) == 20
    with client.db_sessions() as db:
        row = db.get(ActivityAttempt,"attempt-1")
        row.result = {"kind":"practice","score":3,"max_score":3}
        db.get(LessonProgress,(sid,"lesson1-2")).status="completed"
        db.commit()
    refreshed = send(client,"student",auth,"جدد الخطة 10 دقائق",STUDENT).json()
    assert {s["kind"] for s in refreshed["study_plan"]["steps"]} == {"resume", "refresh"}
    assert not provider


def test_plan_parent_scope_and_no_model_history(client,provider):
    student,parent = session(client,"student"),session(client,"parent")
    sid,pid = user_id(client,"student"),user_id(client,"parent")
    put_profile(client,sid,1)
    root=f"/parent/children/{sid}"
    message="اعمللي خطة لابني"
    assert send(client,"parent",parent,message,root+"/progress").status_code==404
    res=send(client,"parent",parent,message,"/parent").json()
    assert "افتح حساب الابن" in res["reply"] and "study_plan" not in res
    with client.db_sessions() as db:
        db.add(ParentChild(parent_id=pid,child_id=sid,slot=1));db.commit()
    res=send(client,"parent",parent,message,root+"/progress").json()
    assert res["private_reply"] and all(s["path"].startswith(root+"/curriculum/books/") for s in res["study_plan"]["steps"])
    assert not provider
    assert client.post("/api/ai/parent/chat",headers=student,json={"message":message,"context_path":root+"/progress"}).status_code==403
    # An older frontend's plan reply is still excluded from model input.
    req=client.post("/api/ai/parent/chat",headers=parent,json={"message":"اشرح الكسور","context_path":root+"/menu","history":[{"role":"user","content":message},{"role":"assistant","content":res["reply"]}]})
    assert req.status_code==200 and provider[-1]["history"]==[]


def test_plan_bounds_curriculum_and_no_review_without_evidence():
    report={"units":[{"id":"u","book_id":"b","items":[{"id":"l1","title":"أول","status":"new"},{"id":"l2","title":"ثاني","status":"new"},{"id":"l3","title":"ثالث","status":"new"}]}],
            "review":[{"lesson_id":"other","score":0,"maximum":10,"title":"غير مصرح"}]}
    plan=make_plan(report,"خطة دراسة 999 دقيقة")
    assert plan["minutes"]==60 and [s["kind"] for s in plan["steps"]]==["new","new","new"]
    assert sum(s["minutes"] for s in plan["steps"])==60
    short=make_plan(report,"خطة دراسة 1 دقيقة")
    assert short["minutes"]==5 and len(short["steps"])==1
    assert make_plan({"units":[]}, "خطة دراسة")=={"minutes":0,"steps":[]}
    assert time_budget("خطة دراسة نص ساعة")==30
    assert not plan_intent("اشرحلي خواص الجمع")
