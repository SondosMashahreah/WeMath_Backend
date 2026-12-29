from datetime import datetime,timedelta,timezone
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from test_phase_one import family,mcq,written,lesson,path,uuid4
from test_coverage import setup_account,create_access_token
from app.cms.jobs import dispatch
from app.cms.history import Revision
from app.models.activity import ActivityAttempt as Attempt


def test_schedule(client):
    h,_,_=setup_account(client)
    board=client.post('/api/cms/main-workspace',headers=h).json()['id']
    data=dict(module='quiz',workspace_id=board,title='test',payload=dict(lesson_id=lesson,questions=[mcq]))
    url='/api/cms/content'
    cid=client.post(url,headers=h,json=data).json()['id']
    url+='/'+str(cid)
    future=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
    for v in [1,2]:
        assert client.post(url+'/release',headers=h,json=dict(version=v,due=future)).is_success
        if v==1:
            assert client.put(url,headers=h,json={**data,'version':1,'title':'updated'}).is_success
    with client.db_sessions() as db:
        assert db.get(Revision,(cid,1)).due is None
        db.get(Revision,(cid,2)).due=datetime.now(timezone.utc)-timedelta(hours=1)
        db.commit()
        dispatch(db)
    assert client.get(url,headers=h).json()['status']=='published'
    assert client.get(url+'/timeline/1',headers=h).json()['title']=='test'
    for answers in ('true','false'):
        doc=client.get(url+'/word?version=3&answers='+answers,headers=h)
        with ZipFile(BytesIO(doc.content)) as z:
            text=''.join(ET.fromstring(z.read('word/document.xml')).itertext())
            assert ('✓' in text)==(answers=='true')


def test_marks_and_deadline(client,family):
    add,start,submit,report,sh=family
    key=add('quiz',questions=[mcq,written],rules=dict(minutes=2,attempts=1,shuffle_options=True))
    row=start(key)
    assert row['deadline']
    assert submit(row,{'0':1,'1':'answer'}).is_success
    assert client.post(path+'start',headers=sh,json=dict(lesson_id=lesson,activity='quiz',resource_key=key,
        request_key=str(uuid4()),restart=True)).status_code==409
    url='/api/cms/content/'+key+'/papers'
    h={'Authorization':'Bearer '+create_access_token('1')}
    assert client.get(url,headers=sh).status_code==403
    assert client.get(url,headers=h).json()['wrong']==[1,0]
    mark=dict(attempt=row['id'],index=1,points=3)
    assert client.post(url,headers=h,json=mark).is_success
    assert client.post(url,headers=h,json=mark).status_code==409
    assert report('results')['results'][0]['score']==3
    assert client.get(path+'history',headers=sh).json()['items'][0]['result']['max_score']==5
    row=start(add('quiz',questions=[mcq],rules=dict(minutes=1)))
    with client.db_sessions() as db:
        db.get(Attempt,row['id']).started_at-=timedelta(minutes=2)
        db.commit()
    assert submit(row,{'0':0}).json()['result']['score']==0


def test_expiry_without_open_browser(client,family):
    from app.cms.jobs import expire
    from app.models.activity import TimedAttempt
    add,start,submit,report,sh=family
    row=start(add('quiz',questions=[mcq],rules=dict(minutes=2)))
    assert submit(row,{'0':0},complete=False).is_success
    with client.db_sessions() as db:
        db.get(Attempt,row['id']).started_at-=timedelta(minutes=3)
        db.get(TimedAttempt,row['id']).due=datetime.now(timezone.utc)-timedelta(seconds=10)
        db.commit()
        expire(db)
    assert report('results')['results'][0]['score']==2


def test_duplicate_and_trash(client):
    h,_,_=setup_account(client)
    board=client.post('/api/cms/main-workspace',headers=h).json()['id']
    data=dict(module='quiz',workspace_id=board,title='Sample',payload=dict(lesson_id=lesson,questions=[mcq]))
    root='/api/cms/content'
    cid=client.post(root,headers=h,json=data).json()['id']
    assert client.get(f'/api/cms/similar?workspace_id={board}&module=quiz&title=sample',headers=h).json()==[cid]
    url=f'{root}/{cid}/status'
    assert client.post(url,headers=h,json=dict(status='archived',version=1)).is_success
    assert client.get(root,headers=h).json()['total']==0
    assert client.get(root+'?status=archived',headers=h).json()['total']==1
    assert client.post(url,headers=h,json=dict(status='draft',version=2)).is_success
    assert client.get(root,headers=h).json()['total']==1
