import pytest
from app.models.learning import StudentProfile,ParentChild
from uuid import uuid4
from test_coverage import setup_account


def publish(client,h,board,module,**payload):
    row=client.post('/api/cms/content',headers=h,json=dict(workspace_id=board,title='مادة تعليمية',
        module=module,payload=payload))
    assert row.status_code==201,row.text
    key=row.json()['id']
    res=client.post(f'/api/cms/content/{key}/status',headers=h,json=dict(status='published',version=1))
    assert res.is_success,res.text
    return str(key)


lesson='lesson1-1'
path='/api/learning/activities/'
mcq=dict(type='mcq',prompt='2+2',options=['4','5'],correct=0,points=2)
written=dict(type='written',prompt='اشرح',options=[],points=3)


@pytest.fixture
def family(client):
    h,_,_=setup_account(client)
    sh,_,uid=setup_account(client,'student')
    ph,_,pid=setup_account(client,'parent')
    with client.db_sessions() as db:
        db.add(StudentProfile(user_id=uid,grade=1))
        db.add(ParentChild(parent_id=pid,child_id=uid,slot=1))
        db.commit()
    board=client.post('/api/cms/main-workspace',headers=h).json()['id']
    def add(module,**payload):
        return publish(client,h,board,module,lesson_id=lesson,**payload)
    def start(key,activity='quiz',restart=False):
        row=client.post(path+'start',headers=sh,json=dict(lesson_id=lesson,activity=activity,
            resource_key=key,request_key=str(uuid4()),restart=restart))
        assert row.is_success,row.text
        return row.json()
    def submit(row,answers,**extra):
        body=dict(request_key=str(uuid4()),version=row['version'],complete=True,
            checkpoint={'answers':answers},active_seconds=0,hints_used=0,interactions=0)
        return client.put(path+row['id'],headers=sh,json={**body,**extra})
    def report(kind):
        res=client.get(f'/api/parents/children/{uid}/'+kind,headers=ph)
        assert res.is_success,res.text
        return res.json()
    return add,start,submit,report,sh


def test_dynamic_completion(client,family):
    add,start,submit,report,sh=family
    quiz=add('quiz',questions=[mcq])
    row=start(quiz)
    assert submit(row,{}).status_code==422
    assert submit(row,{'0':0}).is_success
    assert report('learning')['lessons_completed']==report('progress')['completed']==1
    paper=add('worksheet',questions=[mcq])
    assert report('learning')['lessons_completed']==report('progress')['completed']==0
    assert client.get(path+'dashboard',headers=sh).json()['summary']['lessons_completed']==0
    assert submit(start(paper,'worksheet'),{'0':1}).is_success
    assert report('learning')['lessons_completed']==1
    assert len(report('results')['results'])==1
    from app.cms.models import PublishedResource
    with client.db_sessions() as db:
        resource=db.get(PublishedResource,int(quiz))
        resource.payload={**resource.payload,'title':'نسخة جديدة'}
        db.commit()
    assert report('progress')['completed']==0
    assert len(report('results')['results'])==1


def test_quiz_history(family):
    add,start,submit,report,_=family
    quiz=add('quiz',questions=[mcq,written])
    for i in range(5):
        assert submit(start(quiz,restart=i>0),{'0':i%2,'1':'إجابتي'}).is_success
    rows=report('results')['results']
    assert len(rows)==5 and all(r['max_score']==2 and r['ungraded']==1 for r in rows)
    assert rows[0]['score']==2 and rows[1]['score']==0
    assert all('checkpoint' not in r for r in rows)
    assert not report('learning')['successful']


def test_large_answers(family):
    add,start,submit,report,_=family
    quiz=add('quiz',questions=[written]*80)
    answers={str(i):'س'*900 for i in range(80)}
    saved=submit(start(quiz),answers,complete=False)
    assert saved.is_success,saved.text[:150]
    resumed=start(quiz)
    assert resumed['checkpoint']['answers']==answers
    assert submit(resumed,answers).is_success
    assert report('results')['results'][0]['score'] is None


def test_idle_activity(family):
    add,start,submit,report,_=family
    row=start(add('activity',body='اقرأ'),'activity')
    assert submit(row,{},active_seconds=30).status_code==422
    assert report('learning')['lessons_completed']==0


def test_retry_preserves_previous_completion(client,family):
    add,start,submit,report,sh=family
    quiz=add('quiz',questions=[mcq])
    assert submit(start(quiz),{'0':1}).is_success
    assert start(quiz,restart=True)['status']=='started'
    lesson_data=client.get('/api/learning/lessons/'+lesson,headers=sh).json()
    assert lesson_data['attempts'][0]['percent']==100
    assert report('learning')['lessons_completed']==1
    assert len(report('results')['results'])==1


def test_activity_requires_real_time(client,family):
    from datetime import timedelta
    from app.models.activity import ActivityAttempt
    add,start,submit,report,_=family
    row=start(add('activity',body='اقرأ'),'activity')
    with client.db_sessions() as db:
        db.get(ActivityAttempt,row['id']).updated_at-=timedelta(seconds=14)
        db.commit()
    assert submit(row,{},interactions=2,active_seconds=12).is_success
    assert report('learning')['lessons_completed']==1
