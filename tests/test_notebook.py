from test_coverage import setup_account
from app.models import User
from app.platform import auth
from app.main import app


def test_notebook(client):
    _,_,uid=setup_account(client)
    _,_,other=setup_account(client,'student')
    with client.db_sessions() as db:
        owner, second=db.get(User,uid),db.get(User,other)
    app.dependency_overrides[auth.teacher_required]=lambda: owner
    path='/api/platform/teachers/documents'
    content=dict(start='2026-12-28',end='2026-12-29',sessions=2,principal='ملاحظة',
                 rows=[dict(objective='هدف',procedures='نشاط',evaluation='مناقشة'),dict(procedures='نشاط ثان')])
    plan=dict(kind='plan',title='تحضير',grade=1,book_id='book1',lesson_id='lesson1-1',content=content)
    r=client.post(path,json=plan)
    assert r.status_code==201,r.text[:200]
    row=r.json()
    assert len(row['content']['rows'])==2
    assert client.post(path,json=plan).status_code==409
    assert client.post(path,json=dict(plan,lesson_id='lesson1-2')).status_code==201
    assert client.get(path,params={'lesson_id':'lesson1-1'}).json()['total']==1
    assert client.put(path+'/'+str(row['id']),json=dict(plan,version=1,title='معدّل')).status_code==200
    assert client.post(path,json=dict(plan,content=dict(content,end='2025-01-01'))).status_code==422
    app.dependency_overrides[auth.teacher_required]=lambda: second
    assert client.get(path+'/'+str(row['id'])).status_code==404
    assert client.post(path,json=plan).status_code==201


def test_guides(client):
    h,_,_=setup_account(client)
    board=client.post('/api/cms/main-workspace',headers=h).json()['id']
    module='competition_guide'
    url='/api/platform/competitions/guides'
    for cat,key in [('international',None),('scientific','local-super-pi')]:
        params=dict(category=cat,competition_key=key or '')
        def items():
            return client.get(url,params=params).json()['items']
        asset=client.post('/api/cms/media',headers=h,params=dict(workspace_id=board,module=module,filename='guide.pdf'),
                          content=b'%PDF-1.4\n%%EOF').json()
        ref=dict(kind='document',asset_id=asset['asset_id'],caption='الدليل')
        r=client.post('/api/cms/content',headers=h,json=dict(workspace_id=board,title='دليل المسابقة',
            module=module,payload=dict(category=cat,competition_key=key,media=[ref])))
        assert r.status_code==201,r.text[:200]
        assert items()==[]
        path=f"/api/cms/content/{r.json()['id']}/status"
        pub=client.post(path,headers=h,json=dict(version=1,status='published'))
        assert pub.status_code==200,pub.text[:200]
        assert len(items())==1
        assert client.get(url,params=dict(category='scientific',competition_key='local-math-tools')).json()['items']==[]
        link='/api/media/'+ref['asset_id']
        assert client.get(link).status_code==200
        client.post(path,headers=h,json=dict(status='archived',version=pub.json()['version'])).raise_for_status()
        assert items()==[] and client.get(link).status_code==404


def test_family_reports(client):
    from app.models.learning import ParentChild
    h,_,parent=setup_account(client,'parent')
    _,_,child=setup_account(client,'student')
    path=f'/api/parents/children/{child}'
    assert client.get(path+'/results',headers=h).status_code in (403,404)
    with client.db_sessions() as db:
        db.add(ParentChild(parent_id=parent,child_id=child,slot=1))
        db.commit()
    assert client.get(path+'/results',headers=h).status_code==200
    assert client.get(path+'/lessons/lesson1-1',headers=h).status_code==404
    assert client.get('/api/cms/family-materials',headers=h).status_code==404


def test_cms_lesson_preparation(client):
    from app.cms.models import PublishedResource
    h,_,_=setup_account(client)
    board=client.post('/api/cms/main-workspace',headers=h).json()['id']
    preparation=dict(start='2027-01-02',rows=[dict(objective='الجمع',procedures='مثال',evaluation='سؤال')])
    content=dict(workspace_id=board,title='جمع الأعداد',module='plan',
                 payload=dict(lesson_id='lesson1-1',preparation=preparation))
    row=client.post('/api/cms/content',headers=h,json=content).json()
    client.post(f"/api/cms/content/{row['id']}/status",headers=h,json=dict(status='published',version=1)).raise_for_status()
    with client.db_sessions() as db:
        snapshot=db.get(PublishedResource,row['id'])
        assert snapshot.resource_type=='teacher_plan'
        assert snapshot.payload['preparation']['rows'][0]['objective']=='الجمع'
