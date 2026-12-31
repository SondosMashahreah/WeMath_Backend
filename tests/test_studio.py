from datetime import date, timedelta
from test_activity_checkpoints import fixture, student, start, save
from test_games import teacher
from test_cms import account, state

BASE='/api/studio'


def build(client):
    admin,content,s= fixture(client, 'activity')
    th,_=teacher(client)
    def post(path,h,**data):
        return client.post(BASE+path,headers=h,json=data)
    def get(path,h):
        return client.get(BASE+path,headers=h)
    key=post('/classes',th,name='شعبة أ',book_id='book1').json()['id']
    path=f'/classes/{key}'
    room=get(path,th).json()
    assert post('/join/preview',s,code=room['code']).status_code==200
    assert not get(path,th).json()['members']
    assert post('/join/request',s,code=room['code']).status_code==200
    uid=get(path,th).json()['members'][0]['id']
    item=room['lessons'][0]['items'][0]
    data={k:item[k] for k in ('activity','resource_key','revision','goal')}
    data.update(lesson='lesson1-1',learners=[uid],due=str(date.today()+timedelta(days=1)))
    assert post(path+'/tasks',th,**data).status_code==422
    assert post(path+'/manage',th,action='approve',learner=uid).status_code==200
    return get,post,path,th,s,uid,data,content,admin


def test_explicit_submission_and_private_results(client):
    get,post,path,th,s,uid,data,content,admin=build(client)
    parent=account(client,'guardian')
    assert client.post('/api/parents/children/link',headers=parent,json={'username':'learner','password':'test-password-123'}).status_code==201
    old=start(client,s,content['id'],activity='activity').json()
    save(client,s,old,complete=True)
    tid=post(path+'/tasks',th,**data).json()['id']
    assert client.get('/api/learning/activities/dashboard',headers=s).json()['assignments_available']
    args={k:data[k] for k in ('lesson','activity','resource_key','revision')}
    assert client.get(BASE+path+'/preview',headers=th,params=args).json()['questions']
    submit=f'/submit/{tid}'
    assert post(submit,s,attempt=old['id']).status_code==409
    attempt=start(client,s,content['id'],activity='activity',restart=True).json()
    save(client,s,attempt,complete=True)
    assert get('/mine',s).json()['tasks'][0]['candidate']['score']==3
    assert get(path,th).json()['tasks'][0]['results'][0]['result']=={}
    child=f'/children/{uid}'
    assert get(child,parent).json()['tasks'][0]['candidate'] is None
    assert get(child,account(client,'stranger')).status_code==404
    assert post(submit,s,attempt=attempt['id'],score=100).status_code==422
    assert post(submit,s,attempt=attempt['id']).status_code==200
    assert post(submit,s,attempt=attempt['id']).status_code==200
    report=get(path,th).json()
    assert report['goals'][0]['points']==3 and report['goals'][0]['submitted']==1
    assert 'checkpoint' not in str(report)
    assert get(child,parent).json()['tasks'][0]['status']=='done'
    post('/leave/'+str(report['id']),s)
    assert get(path,th).json()['tasks'][0]['results']==[]


def test_ownership_membership_and_closed_resources(client):
    get,post,path,th,s,uid,data,content,admin=build(client)
    other,_=teacher(client,'teacher.second')
    assert get(path,other).status_code==404
    assert post(path+'/tasks',other,**data).status_code==404
    assert get('/classes',s).status_code in (401,403)
    room=get(path,th).json()
    assert post('/join/request',student(client,'wrong',2),code=room['code']).status_code==403
    assert post(path+'/manage',th,action='rotate').status_code==200
    assert post('/join/request',s,code=room['code']).status_code==404
    assert post(path+'/manage',th,action='taught',lesson='lesson2-1').status_code==404
    assert post(path+'/manage',th,action='group',learner=uid,team='فريق').status_code==200
    assert post(path+'/tasks',th,**(data|{'revision':'old'})).status_code==409
    assert post(path+'/tasks',th,**(data|{'learners':[uid,999]})).status_code==422
    tid=post(path+'/tasks',th,**data).json()['id']
    assert post(f'/submit/{tid}',student(client,'outside'),attempt='x').status_code==404
    state(client,admin,content,'archived')
    assert get('/mine',s).json()['tasks'][0]['status']=='closed'
    assert post(f'/submit/{tid}',s,attempt='x').status_code==409
    assert post(path+f'/cancel/{tid}',th).status_code==200
    assert get('/mine',s).json()['tasks']==[]
