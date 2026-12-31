from datetime import timedelta, datetime, timezone
from test_studio import build
from test_activity_checkpoints import save, start
from test_games import teacher
from test_cms import account
from app.api import insights
from app.models.studio import Task
from app.models.insights import StudentSignal
from app.models import User

BASE='/api/insights/'


def link(client):
    p=account(client,'family.one')
    r=client.post('/api/parents/children/link',headers=p,json={'username':'learner','password':'test-password-123'})
    assert r.status_code==201
    return p


def test_visible_signal_is_private_and_expires(client,monkeypatch):
    _,_,_,th,s,uid,*_=build(client)
    p=link(client)
    url=BASE+'presence'
    assert client.get(url,headers=th).status_code in (401,403)
    assert client.post(BASE+'signal',headers=p).status_code==403
    assert client.post(BASE+'signal',headers=s).status_code==200
    assert client.get(url,headers=account(client,'another')).json()=={}
    assert 0 < client.get(url,headers=p).json()[str(uid)]['seconds'] <= 100
    assert client.get(BASE+'student',headers=s).json()['weekly']['current']['days']==0
    stamp=insights.now()
    monkeypatch.setattr(insights,'now',lambda:stamp+timedelta(seconds=101))
    assert client.get(url,headers=p).json()[str(uid)]['seconds']==0
    monkeypatch.setattr(insights,'now',lambda:stamp)
    client.post('/api/auth/logout',headers=s)
    assert client.get(url,headers=p).json()[str(uid)]['seconds']==0


def test_deadlines_receipts_privacy_and_results(client):
    _,post,path,th,s,uid,data,content,_=build(client)
    p=link(client)
    def get(role,headers):
        r=client.get(BASE+role,headers=headers)
        assert r.status_code==200,r.text
        return r.json()
    child=f'children/{uid}'
    assert client.get(BASE+child,headers=account(client,'other')).status_code==404
    tid=post(path+'/tasks',th,**data).json()['id']
    today=insights.now().astimezone(insights.LOCAL).date()
    def due(days):
        with client.db_sessions() as db:
            db.get(Task,tid).due=today+timedelta(days=days)
            db.commit()
    due(1)
    notice=get('student',s)['notices'][0]
    assert notice['kind']=='tomorrow'
    mark=BASE+'student/read'
    for _ in range(2):
        assert client.post(mark,headers=s,json={'keys':[notice['key']]}).json()['notices'][0]['read']
    assert get('student',s)['notices'][0]['read']
    assert not get(child,p)['notices'][0]['read']
    assert client.post(BASE+child+'/read',headers=p,json={'keys':[notice['key']]}).status_code==409
    due(0)
    assert get('student',s)['notices'][0]['kind']=='today'
    due(-1)
    assert get('student',s)['notices'][0]['kind']=='overdue'
    other,_=teacher(client,'second.teacher')
    assert get('teacher',other)['notices']==[]
    row=start(client,s,content['id'],activity='activity').json()
    save(client,s,row,complete=True,checkpoint={'answers':{'0':1}})
    assert get('teacher',th)['tips']==[]
    assert post(f'/submit/{tid}',s,attempt=row['id']).status_code==200
    report=get('teacher',th)
    assert report['tips'] and report['weekly']['current']['late']==1
    assert report['weekly']['current']['submitted']==1
    assert get(child,p)['weekly']['current']['submitted']==1
    assert {n['kind'] for n in get('student',s)['notices']}=={'submitted','finish'}
    assert 'answers' not in str(report) and 'checkpoint' not in str(report)
    post(path+f'/cancel/{tid}',th)
    assert get('teacher',th)['notices']==[]


def test_migration_guard(client):
    _,_,_,_,s,*_=build(client)
    with client.db_sessions() as db:
        StudentSignal.__table__.drop(db.get_bind())
    assert client.get(BASE+'student',headers=s).status_code==503
    assert client.get('/api/learning/activities/dashboard',headers=s).status_code==200
