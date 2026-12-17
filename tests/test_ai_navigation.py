from app.models.curriculum import CurriculumBook, CurriculumUnit, CurriculumLesson
from app.models.learning import ParentChild
from test_ai_roles import session
from test_ai_context import provider, user_id, put_profile


def send_name(client, role, auth, message, path):
    return client.post(f"/api/ai/{role}/chat", headers=auth,
        json={"message": message, "context_path": path})


def test_named_navigation_finds_real_unit_and_lesson_in_own_grade(client, provider):
    auth = session(client, "student")
    put_profile(client, user_id(client, "student"), 1)
    with client.db_sessions() as db:
        db.get(CurriculumUnit, "unit1").title = "الأعداد الصحيحة"
        db.get(CurriculumLesson, "lesson1-1").title = "خواص العمليات على الأعداد الصحيحة"
        db.get(CurriculumLesson, "lesson2-1").title = "عنوان للصف الثاني"
        db.commit()
    res = send_name(client, "student", auth, "افتحلي درس الاعداد الصحيحة", "/student/dashboard")
    assert res.status_code == 200
    data = res.json()
    assert data["private_reply"] is True
    assert data["navigation_options"] == [{"path": "/student/books/book1/units/unit1",
        "label": "وحدة: الأعداد الصحيحة", "detail": "كتاب 1 – الفصل الأول"}]
    res = send_name(client, "student", auth, "وديني على درس خواص العمليات", "/student/curriculum")
    assert res.json()["navigation_options"][0]["path"].endswith("/lessons/lesson1-1")
    res = send_name(client, "student", auth, "افتحلي درس عنوان للصف الثاني", "/student/dashboard")
    assert res.json()["navigation_options"] == []
    assert not provider


def test_named_navigation_ambiguous_titles_offer_actual_results(client, provider):
    auth = session(client, "student")
    put_profile(client, user_id(client, "student"), 1)
    with client.db_sessions() as db:
        db.get(CurriculumLesson, "lesson1-1").title = "جمع الكسور"
        db.get(CurriculumLesson, "lesson1-2").title = "طرح الكسور"
        db.commit()
    res = send_name(client, "student", auth, "افتحلي درس الكسور", "/student/dashboard")
    assert len(res.json()["navigation_options"]) == 2 and not provider
    assert all(option["path"].startswith("/student/books/book1/") for option in res.json()["navigation_options"])
    # A normal explanation remains an LLM request.
    assert send_name(client, "student", auth, "اشرحلي درس الكسور", "/student/dashboard").status_code == 200
    assert len(provider) == 1


def test_named_navigation_parent_ownership_and_teacher_grade(client, provider):
    student, parent, teacher = (session(client,role) for role in ("student","parent","teacher"))
    sid, pid = user_id(client,"student"), user_id(client,"parent")
    put_profile(client,sid,1)
    with client.db_sessions() as db:
        db.get(CurriculumLesson, "lesson1-1").title = "جمع الأعداد"
        db.commit()
    root = f"/parent/children/{sid}"
    assert send_name(client,"parent",parent,"افتحلي درس جمع الاعداد",root+"/progress").status_code==404
    assert send_name(client,"parent",parent,"افتحلي درس جمع الاعداد","/parent").json()["navigation_options"]==[]
    with client.db_sessions() as db:
        db.add(ParentChild(parent_id=pid,child_id=sid,slot=1));db.commit()
    result = send_name(client,"parent",parent,"افتحلي درس جمع الاعداد",root+"/progress").json()
    assert result["navigation_options"][0]["path"].startswith(root+"/curriculum/books/")
    result = send_name(client,"teacher",teacher,"افتحلي درس جمع الاعداد","/teachers/curriculum/grades/1").json()
    assert result["navigation_options"][0]["path"].startswith("/teachers/curriculum/grades/1/books/")
    assert send_name(client,"teacher",teacher,"افتحلي درس جمع الاعداد","/teachers").json()["navigation_options"]==[]
    assert not provider


def test_named_navigation_respects_high_school_track(client, provider):
    auth = session(client, "student")
    uid = user_id(client,"student")
    put_profile(client,uid,12,"علمي")
    with client.db_sessions() as db:
        db.get(CurriculumBook,"book12").classification_label="أدبي"
        db.get(CurriculumLesson,"lesson12-1").title="عنوان أدبي"
        db.commit()
    res = send_name(client,"student",auth,"افتحلي درس عنوان ادبي","/student/dashboard")
    assert res.json()["navigation_options"]==[] and not provider
