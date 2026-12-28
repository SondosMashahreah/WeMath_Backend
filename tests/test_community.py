from sqlalchemy import select
from app.models import User, Role, UserRole
from app.auth.jwt import create_access_token
from app.platform.auth import issue_session

BASE='/api/community'


def account(client,role):
    with client.db_sessions() as db:
        u=User(full_name=role,username=role,password_hash='test')
        r=db.scalar(select(Role).where(Role.name==role)) or Role(name=role)
        db.add_all([u,r])
        db.flush()
        db.add(UserRole(user_id=u.id,role_id=r.id))
        db.commit()
        token=issue_session(db,u)['access_token'] if role=='teacher' else create_access_token(str(u.id))
        return {'Authorization':'Bearer '+token}


def publish(c,a,kind,**kw):
    data=dict(title='عنوان',body='تفاصيل',kind=kind,state='published')
    data.update(kw)
    res=c.post(BASE+'/admin/posts',json=data,headers=a)
    assert res.is_success,res.text
    return c.get(BASE+'/admin/posts?kind='+kind,headers=a).json()['items'][0]['id']


def feed(c,h=None,role='guest'):
    res=c.get(BASE+'/feed?role='+role,headers=h)
    assert res.is_success,res.text
    return res.json()


def test_scope(client):
    c=client
    a,s,t=[account(c,r) for r in ('admin','student','teacher')]
    assert c.get(BASE+'/admin/posts?kind=news',headers=s).status_code==403
    assert c.get(BASE+'/feed?role=parent',headers=s).status_code==403
    n=publish(c,a,'notice',audience='teacher')
    publish(c,a,'ad',starts='2001-01-01',ends='2001-02-01')
    assert not feed(c)['items'] and not feed(c,s,'student')['items']
    assert not feed(c,t,'teacher')['items'][0]['read']
    assert c.post(f'{BASE}/read/{n}?role=teacher&version=1',headers=t).is_success
    assert feed(c,t,'teacher')['items'][0]['read']


def test_review(client):
    c=client
    a,s,p=[account(c,r) for r in ('admin','student','parent')]
    for kind,state in [('ticket','answered'),('work','published')]:
        data=dict(kind=kind,title='مشاركة',body='تجربة',category='suggestion' if kind=='ticket' else '')
        assert c.post(BASE+'/send?role=student',json=data,headers=s).is_success
        pid=feed(c,s,'student')['mine'][0]['id']
        assert not feed(c)['items']
        path=f'{BASE}/admin/review/{pid}'
        review=dict(state=state,version=1,reply='خاص')
        if kind=='ticket':
            assert c.post(path,headers=a,json=dict(review,state='published')).status_code==422
        assert c.post(path,headers=a,json=review).is_success
        assert c.post(path,headers=a,json=review).status_code==409
    assert len(feed(c,s,'student')['mine'])==2
    assert not feed(c,p,'parent')['mine']
    assert len(feed(c)['items'])==1 and 'reply' not in feed(c)['items'][0]


def test_events(client):
    c=client
    a,s,p=[account(c,r) for r in ('admin','student','parent')]
    publish(c,a,'award',category='attendance')
    pid=publish(c,a,'event',event_date=feed(c)['today'])
    url=BASE+f'/register?role=student&ref=h{pid}'
    assert c.post(url,headers=s).is_success
    assert c.post(url,headers=s).status_code==409
    row=c.get(BASE+f'/admin/roster?ref=h{pid}',headers=a).json()[0]
    assert c.post(BASE+f"/admin/mark?ref=h{pid}&member={row['member']}&role=student",
                  headers=a,json=dict(attended=True,result='ممتاز',version=1)).is_success
    event,award=feed(c,s,'student')['items']
    assert event['result']=='ممتاز' and award['earned']
    assert 'result' not in feed(c,p,'parent')['items'][0]


def test_media(client):
    c=client
    a,s=[account(c,r) for r in ('admin','student')]
    raw=b'%PDF-1.4\n%%EOF'
    f=c.post(BASE+'/admin/media?filename=test.pdf',headers=a,content=raw)
    assert f.is_success,f.text
    aid=f.json()['id']
    assert len(c.get(BASE+'/admin/media?q=test',headers=a).json())==1
    assert c.get('/api/cms/media/'+aid,headers=a).content==raw
    pid=publish(c,a,'news',asset=aid,state='draft')
    assert c.get(BASE+f'/file/{pid}').status_code==404
    pid=publish(c,a,'news',asset=aid)
    assert c.get(BASE+f'/file/{pid}').content==raw
    work=c.post(BASE+'/work-file?role=student&filename=test.pdf',headers=s,content=raw)
    assert work.is_success,work.text
    assert len(c.get(BASE+'/admin/media',headers=a).json())==1
