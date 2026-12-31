from test_activity_checkpoints import fixture, start, save, student
from test_cms import state, account
PATH='/api/learning/activities/dashboard'

def test_private_dashboard_empty_and_profile_gate(client):
    h=student(client)
    r=client.get(PATH,headers=h);assert r.status_code==200,r.text
    d=r.json();assert d['summary']['completed']==0 and d['summary']['published']==0
    assert d['summary']['lessons']==2 and d['units'][0]['lessons']==2
    assert d['resume']==d['achievements']==d['suggested']==[]
    assert d['mastery_assessed'] is False and d['assignments_available'] is False
    assert client.get(PATH).status_code==401
    assert client.get(PATH,headers=account(client,'parent')).status_code==403
    scientific=student(client,'scientific',12)
    assert client.get(PATH,headers=scientific).status_code==409

def test_counts_resume_achievements_and_restart_do_not_inflate(client):
    _,content,h=fixture(client)
    d=client.get(PATH,headers=h).json();assert len(d['suggested'])==1
    assert d['topics'][0]['goal']=='أجمع عددين'
    row=start(client,h,content['id']).json()
    d=client.get(PATH,headers=h).json();assert d['summary']['in_progress']==1 and d['suggested']==[]
    save(client,h,row,complete=True).json()
    client.put('/api/learning/lessons/lesson1-1/progress',headers=h,json={'activity':'completed'})
    d=client.get(PATH,headers=h).json();assert d['summary']['completed']==1
    assert d['summary']['lessons_completed']==1 and d['units'][0]['completed']==1
    assert d['units'][0]['items'][0]['status']=='completed'
    assert 'score' not in d['achievements'][0]['result']
    assert 'checkpoint' not in d['achievements'][0] and 'student_id' not in d['achievements'][0]
    row=start(client,h,content['id'],restart=True).json()
    d=client.get(PATH,headers=h).json();assert d['summary']['completed']==1 and d['summary']['in_progress']==1
    save(client,h,row,complete=True)
    d=client.get(PATH,headers=h).json();assert d['summary']['completed']==1 and d['summary']['attempts']==2
    assert len(d['achievements'])==1 and d['topics'][0]['completed']==1
    other=student(client,'other')
    d=client.get(PATH,headers=other).json();assert d['summary']['completed']==0 and d['summary']['attempts']==0
    assert len(d['suggested'])==1

def test_revision_archival_and_grade_changes_filter_dashboard(client):
    admin,content,h=fixture(client);row=start(client,h,content['id']).json();save(client,h,row,complete=True)
    edited={k:content[k] for k in ('title','payload','workspace_id','module','version')};edited['title']='عنوان جديد'
    edited=client.put(f"/api/cms/content/{content['id']}",headers=admin,json=edited).json()
    assert client.get(PATH,headers=h).json()['summary']['completed']==1
    published=state(client,admin,edited,'published').json()
    d=client.get(PATH,headers=h).json();assert d['summary']['completed']==0 and d['resume'][0]['status']=='updated'
    state(client,admin,published,'archived')
    d=client.get(PATH,headers=h).json();assert d['summary']['published']==0 and d['resume']==[]
    grade2=student(client,'grade.two',2)
    assert client.get(PATH,headers=grade2).json()['summary']['attempts']==0


def test_teacher_publication_and_scientific_filter(client):
    from test_games import teacher, new, transition
    from app.models import CurriculumBook
    from app.models.learning import StudentProfile
    from sqlalchemy import select
    admin,_,h=fixture(client)
    th,_=teacher(client)
    draft=new(client,th)
    review=transition(client,th,draft,'review').json()
    assert transition(client,admin,review,'published',True).status_code==200
    data=client.get(PATH,headers=h).json()
    assert any(i['resource_key']==f"teacher-game-{draft['id']}" for i in data['suggested'])
    with client.db_sessions() as db:
        db.scalar(select(StudentProfile)).track='علمي'
        db.get(CurriculumBook,'book1').classification_label='أدبي'
        db.commit()
    data=client.get(PATH,headers=h).json()
    assert not data['units'] and not data['suggested']
