import json
from sqlalchemy import select
from app.models import User
from app.models.learning import ParentChild
from app.cms.models import Workspace, Content, PublishedResource
from app.games.models import TeacherGame
from test_ai_roles import session
from test_ai_context import provider, context, user_id, put_profile

STUDENT = "/student/books/book1/units/unit1/lessons/lesson1-1"
TEACHER = "/teachers/curriculum/grades/1/books/book1/units/unit1/lessons/lesson1-1"


def add_resource(db, uid, kind, title, *, audience="students", status="published", lesson="lesson1-1", **extra):
    ws = Workspace(name="Test", modules=[kind], team_type=audience)
    db.add(ws); db.flush()
    row = Content(workspace_id=ws.id, module=kind, title=title, payload={}, status=status, author_id=uid)
    db.add(row); db.flush()
    db.add(PublishedResource(content_id=row.id, lesson_id=lesson,
        resource_type=("teacher_" if audience=="teachers" else "")+kind,
        payload={"title": title, **extra}))
    db.flush()
    return str(row.id)


def send(client, role, auth, path, message, **extra):
    return client.post("/api/ai/"+role+"/chat", headers=auth,
                       json={"message":message, "context_path":path, **extra})


def test_audience_and_owned_child_boundaries(client, provider):
    student, teacher, parent = [session(client, r) for r in ("student", "teacher", "parent")]
    sid, tid, pid = [user_id(client,r) for r in ("student", "teacher", "parent")]
    put_profile(client,sid,1)
    with client.db_sessions() as db:
        student_key=add_resource(db,sid,"activity","نشاط الطالب",text="تدريب منشور للطالب")
        teacher_key=add_resource(db,tid,"activity","نشاط المعلم",audience="teachers",text="تعليمات المعلم")
        add_resource(db,tid,"plan","خطة المعلم",audience="teachers",text="خطة منشورة")
        add_resource(db,sid,"activity","مسودة",status="draft",text="محتوى سري")
        db.commit()
    assert send(client,"student",student,STUDENT+"/activities/activity","اشرحلي",resource_key=student_key).status_code==200
    assert context(provider[-1])["resource"]["title"]=="نشاط الطالب"
    before=len(provider)
    assert send(client,"student",student,STUDENT+"/activities/activity","اشرحلي",resource_key=teacher_key).status_code==404
    assert len(provider)==before
    assert send(client,"teacher",teacher,TEACHER,"اشرح النشاط").status_code==200
    assert context(provider[-1])["resource"]["title"]=="نشاط المعلم"
    assert send(client,"teacher",teacher,TEACHER,"اشرح دفتر التحضير").status_code==200
    assert context(provider[-1])["resource"]["text"]=="خطة منشورة"
    assert send(client,"student",student,STUDENT,"اشرح دفتر التحضير").status_code==200
    assert context(provider[-1])["resource"]["status"]=="not_allowed"
    path=f"/parent/children/{sid}/curriculum/books/book1/units/unit1/lessons/lesson1-1"
    assert send(client,"parent",parent,path,"اشرح النشاط").status_code==404
    with client.db_sessions() as db:
        db.add(ParentChild(parent_id=pid,child_id=sid,slot=1));db.commit()
    assert send(client,"parent",parent,path,"اشرح النشاط").status_code==200
    assert context(provider[-1])["resource"]["title"]=="نشاط الطالب"
    assert send(client,"parent",parent,path,"شو موارد الدرس").status_code==200
    assert context(provider[-1])["resources"]==[{"kind":"activity","label":"نشاط","titles":["نشاط الطالب"],"more":False}]


def test_assessment_and_game_projection_and_selection(client,provider):
    auth=session(client,"student")
    sid=user_id(client,"student")
    put_profile(client,sid,1)
    with client.db_sessions() as db:
        quiz=add_resource(db,sid,"quiz","اختبار الوحدة",text="secret exam body",questions=[{"prompt":"secret prompt","correct":0}])
        film=add_resource(db,sid,"film","فيديو الشرح",url="https://example.invalid/secret.mp4")
        add_resource(db,sid,"film","فيديو ثان",text="وصف الفيديو")
        game=TeacherGame(teacher_id=sid,title="لعبة",grade=1,game={},status="published",
            published_lesson_id="lesson1-1",published_payload={"title":"لعبة الكسور","game":{"kind":"fractions","instructions":"اختر الكسر","items":[{"answer":"secret game answer"}]}})
        db.add(game);db.flush()
        key=f"teacher-game-{game.id}"
        db.commit()
    assert send(client,"student",auth,STUDENT+"/activities/quiz","اشرح الاختبار",resource_key=quiz).status_code==200
    info=context(provider[-1])["resource"]
    assert info["status"]=="assessment_metadata" and "secret" not in json.dumps(info)
    assert send(client,"student",auth,STUDENT,"اشرح الفيديو").status_code==200
    assert context(provider[-1])["resource"]["status"]=="choose_resource"
    assert send(client,"student",auth,STUDENT,"اشرح فيديو ثان").status_code==200
    assert context(provider[-1])["resource"]["text"]=="وصف الفيديو"
    assert send(client,"student",auth,STUDENT+"/activities/film","اشرحلي",resource_key=film).status_code==200
    info=context(provider[-1])["resource"]
    assert info["status"]=="attachment_only" and "example.invalid" not in json.dumps(info)
    assert send(client,"student",auth,STUDENT+"/activities/game","كيف ألعب",resource_key=key).status_code==200
    info=context(provider[-1])["resource"]
    assert info["instructions"]=="اختر الكسر" and "secret game answer" not in json.dumps(info)
    assert send(client,"student",auth,STUDENT+"/activities/film","اشرح",resource_key=key).status_code==404
