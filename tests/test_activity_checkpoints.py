import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, func
from app.models.activity import ActivityAttempt
from test_cms import setup, create, state, account

BASE='/api/learning/activities'
def uid():return str(uuid.uuid4())
def student(client,name='learner',grade=1):
    r=client.post('/api/auth/register',json={'username':name,'full_name':'طالب','password':'test-password-123','role':'student','grade':grade})
    assert r.status_code==201,r.text
    return {'Authorization':'Bearer '+r.json()['access_token']}
def fixture(client, module='worksheet'):
    admin,_,workspace,_=setup(client, [module])
    row=create(client,admin,workspace,module,questions=[{'prompt':'2+2','options':['4','5'],'correct':0,'points':3}],learning_goal='أجمع عددين',hints=['فكر في الوحدات'])
    r=state(client,admin,row,'published');assert r.status_code==200,r.text
    return admin,r.json(),student(client)
def start(client,headers,key,**changes):
    return client.post(BASE+'/start',headers=headers,json={'lesson_id':'lesson1-1','activity':'worksheet','resource_key':str(key),'request_key':uid(),**changes})
def save(client,headers,row,**changes):
    return client.put(BASE+'/'+row['id'],headers=headers,json={'version':row['version'],'request_key':uid(),'checkpoint':{'answers':{'0':0},'workspace.stage':1},'active_seconds':30,'hints_used':1,'interactions':4,**changes})

def test_resume_idempotency_conflicts_completion_and_privacy(client):
    admin,content,h=fixture(client);request=uid()
    r=start(client,h,content['id'],request_key=request);assert r.status_code==200,r.text
    row=r.json();assert start(client,h,content['id'],request_key=request).json()['id']==row['id']
    assert start(client,h,content['id']).json()['id']==row['id']
    with client.db_sessions() as db:
        db.get(ActivityAttempt,row['id']).updated_at=datetime.now(timezone.utc)-timedelta(seconds=35);db.commit()
    request=uid();r=save(client,h,row,request_key=request);assert r.status_code==200,r.text
    saved=r.json();assert saved['active_seconds']==30 and saved['version']==2
    replay=save(client,h,row,request_key=request).json()
    assert datetime.fromisoformat(replay['server_now']) >= datetime.fromisoformat(saved['server_now'])
    assert replay == {**saved, 'server_now': replay['server_now']}
    assert save(client,h,row,request_key=request,interactions=5).status_code==409
    assert save(client,h,row).status_code==409
    assert start(client,h,content['id']).json()['checkpoint']==saved['checkpoint']
    other=student(client,'other')
    assert save(client,other,saved).status_code==404
    assert client.get(BASE+'/recent',headers=other).json()['items']==[]
    parent=account(client,'readonly.parent')
    assert start(client,parent,content['id']).status_code==403
    assert client.get(BASE+'/recent',headers=parent).status_code==403
    assert save(client,parent,saved).status_code==403
    assert start(client,student(client,'wrong.grade',2),content['id']).status_code==403
    complete=save(client,h,saved,complete=True).json()
    assert complete['status']=='completed' and complete['result']=={'kind':'participation','mastery_assessed':False}
    assert save(client,h,complete).status_code==409
    latest=start(client,h,content['id'],restart=True).json();assert latest['id']!=row['id'] and latest['checkpoint']=={}
    assert [r['id'] for r in client.get(BASE+'/recent',headers=h).json()['items']]==[latest['id']]

def test_published_revision_and_archive(client):
    admin,content,h=fixture(client);row=start(client,h,content['id']).json()
    edited={k:content[k] for k in ('title','payload','workspace_id','module','version')};edited['title']='محتوى محدث'
    r=client.put(f"/api/cms/content/{content['id']}",headers=admin,json=edited);assert r.status_code==200,r.text
    assert save(client,h,row).status_code==200 # Editing a draft must not invalidate published content.
    published=state(client,admin,r.json(),'published').json()
    assert save(client,h,row).status_code==409
    fresh=start(client,h,content['id']).json();assert fresh['content_changed'] and fresh['checkpoint']=={}
    state(client,admin,published,'archived')
    assert save(client,h,fresh).status_code==404
    assert client.get(BASE+'/recent',headers=h).json()['items']==[]

def test_validation_time_caps_and_no_demo_records(client):
    _,content,h=fixture(client);row=start(client,h,content['id']).json()
    for checkpoint in ({'x':'a'*4001},{'x':list(range(1001))},{'__proto__':{}},{'x':[[[[[[[[[1]]]]]]]]]}):
        assert save(client,h,row,checkpoint=checkpoint).status_code==422
    saved=save(client,h,row,active_seconds=86400).json();assert saved['active_seconds']<=3
    assert start(client,h,'missing').status_code==404
    assert client.post(BASE+'/start',headers=h,json={'lesson_id':'lesson1-2','activity':'quiz','resource_key':'resource','request_key':uid()}).status_code==404
    with client.db_sessions() as db:assert db.scalar(select(func.count()).select_from(ActivityAttempt))==1

def test_missing_migration_returns_actionable_503(client):
    _,content,h=fixture(client)
    with client.db_sessions() as db:ActivityAttempt.__table__.drop(db.get_bind())
    r=start(client,h,content['id']);assert r.status_code==503 and 'قاعدة البيانات' in r.json()['detail']
    assert client.get('/api/learning/lessons/lesson1-1',headers=h).status_code==200


def test_lesson_progress_is_private_versioned_and_restartable(client):
    admin, content, headers = fixture(client)
    path = '/api/learning/lessons/lesson1-1'
    def attempts(user=headers):
        return client.get(path, headers=user).json()['attempts']
    assert attempts() == []
    row = start(client, headers, content['id']).json()
    assert row['percent'] == 0
    saved = save(client, headers, row).json()
    assert attempts()[0]['percent'] == saved['percent'] == 99
    assert 'checkpoint' not in attempts()[0]
    assert attempts(student(client, 'different')) == []
    assert save(client, headers, saved, complete=True).json()['percent'] == 100
    assert attempts()[0]['percent'] == 100
    start(client, headers, content['id'], restart=True)
    assert len(attempts()) == 1 and attempts()[0]['percent'] == 100
    edited = {k: content[k] for k in ('title', 'payload', 'workspace_id', 'module', 'version')}
    edited['title'] = 'ورقة جديدة'
    draft = client.put(f"/api/cms/content/{content['id']}", headers=admin, json=edited).json()
    state(client, admin, draft, 'published')
    assert attempts() == []


def test_partial_progress_uses_saved_work_not_elapsed_time():
    from types import SimpleNamespace
    from app.activities.lesson_map import percent
    row = SimpleNamespace(status='started', activity='film', checkpoint={'watched.source': 62})
    assert percent(row, {'url': 'https://example.org/film.mp4'}) == 62
    row.activity = 'game'
    row.checkpoint = {'game.solved': [1, 2]}
    assert percent(row, {'game': {'items': [{}, {}, {}]}}) == 66
    row.checkpoint = {'answers': {'0': 0, '99': 1}}
    assert percent(row, {'questions': [{}, {}]}) == 50
    assert percent(row, {}) == 0
    row.status = 'completed'
    assert percent(row, {}) == 100
