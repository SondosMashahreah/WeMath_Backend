from test_cms import setup, create, state, account
from test_activity_checkpoints import student
from test_teams_media import upload
from app.core.config import settings
from app.cms import storage

base = '/api/cms/'
question = {'type':'true_false','prompt':'2>1','options':['صح','خطأ'],'correct':0}


def test_accounts_and_family(client):
    admin,editor,_,_=setup(client)
    parent=account(client,'parentone')
    other=account(client,'parenttwo')
    child=student(client)
    for path in ['accounts','overview','audit','teacher-history','accounts/1/classes']:
        assert client.get(base+path,headers=editor).status_code==403
    overview=client.get(base+'overview?days=7',headers=admin).json()
    assert len(overview['series'])==7 and overview['roles']['student']==1
    def find(q):
        return client.get(base+'accounts?q='+q,headers=admin).json()['items'][0]
    row=find('learner')
    assert 'password' not in str(row)
    uid=row['id']
    assert client.get(base+f'accounts/{uid}/classes',headers=admin).json()==[]
    a,b=find('parentone')['id'],find('parenttwo')['id']
    url=base+f'accounts/{uid}'
    def move(old,new,headers=admin):
        return client.put(url+'/parent',json={'previous':old,'parent':new},headers=headers).status_code
    assert move(None,a,parent)==403
    assert move(None,uid)==422
    assert move(None,a)==200
    assert move(None,b)==409
    assert find('learner')['family'][0]['id']==a
    assert move(a,b)==200
    assert not client.get('/api/parents/children',headers=parent).json()['children']
    assert client.get('/api/parents/children',headers=other).json()['children'][0]['id']==uid
    assert move(b,None)==200
    assert client.get('/api/auth/me',headers=child).status_code in (401,403)
    assert client.get(base+'audit?group=family&q=transfer',headers=admin).json()['total']==3
    body=dict(name='طالب جديد',email=None,active=False,version=find('learner')['version'])
    assert client.patch(url,json=body,headers=editor).status_code==403
    assert client.patch(url,json=body,headers=admin).status_code==200
    assert not find('learner')['active']
    assert client.patch(url,json=body,headers=admin).status_code==409
    assert client.patch(base+'accounts/'+str(find('administrator')['id']),json=body,headers=admin).status_code==403


def test_scoped_banks_and_materials(client):
    admin,editor,board,_=setup(client)
    home=client.post(base+'main-workspace',headers=admin).json()
    parent=account(client,'parentone')
    learner=student(client)
    for a in ['parents','students','teachers']:
        body=dict(workspace_id=home['id'],kind='question',title=a,payload=question,audience=a)
        assert client.post(base+'exams/bank',headers=admin,json=body).status_code==201
    for a in ['students','parents','teachers']:
        rows=client.get(base+f"exams/bank?workspace_id={home['id']}&audience={a}",headers=admin).json()
        assert rows['total']==1 and rows['items'][0]['title']==a
        assert '_audience' not in rows['items'][0]['payload']
    assert client.post(base+'exams/bank',headers=editor,json=dict(body,workspace_id=board['id'],audience='parents')).status_code==403
    for a in ['teachers','students']:
        create(client,admin,home,'worksheet',lesson_audience=a)
        data=client.get(base+'content?area='+a,headers=admin).json()
        assert data['total']==1 and data['items'][0]['payload']['lesson_audience']==a
    pdf=b'%PDF-1.7\nexample\n%%EOF'
    key=upload(client,admin,home,'parent_quiz',pdf).json()['asset_id']
    row=create(client,admin,home,'parent_quiz',category='general',questions=[question],media=[dict(kind='document',asset_id=key)])
    live=state(client,admin,row,'published').json()
    assert client.get('/api/media/'+key).status_code==404
    assert client.get('/api/platform/entries/cms-'+str(row['id'])).status_code==404
    assert client.get(base+'family-materials',headers=learner).status_code==403
    assert client.get(base+'family-materials',headers=parent).json()['items'][0]['questions']
    url='/api/parents/material-media/'+key
    assert client.get(url,headers=parent).content==pdf
    assert client.get(url,headers=learner).status_code==403
    assert state(client,admin,live,'archived').status_code==200
    assert client.get(url,headers=parent).status_code==404
    tip=create(client,admin,home,'assistant',category='general',summary='تعليمات')
    assert state(client,admin,tip,'published').status_code==200
    assert client.get(base+'assistant-materials').json()['total']==1


def test_private_storage(client,monkeypatch):
    import httpx
    admin,_,board,_=setup(client)
    monkeypatch.setattr(settings,'CMS_STORAGE','supabase')
    monkeypatch.setattr(settings,'SUPABASE_URL','https://example.supabase.co')
    monkeypatch.setattr(settings,'SUPABASE_SECRET_KEY','sb_secret_fake')
    objects={}
    public=False
    def request(method,url,headers,**kwargs):
        assert headers['apikey']=='sb_secret_fake'
        r=httpx.Request(method,url)
        if '/bucket/' in url:
            return httpx.Response(200,json={'public':public},request=r)
        if method=='POST':
            objects[url]=kwargs['content']
            return httpx.Response(200,json={},request=r)
        return httpx.Response(200,content=objects[url.replace('/authenticated/','/')],request=r)
    monkeypatch.setattr(storage.httpx,'request',request)
    pdf=b'%PDF-1.7\nexample\n%%EOF'
    key=upload(client,admin,board,'worksheet',pdf).json()['asset_id']
    assert client.get(base+'media/'+key,headers={**admin,'Range':'bytes=1-3'}).content==b'PDF'
    assert client.get('/api/media/'+key).status_code==404
    public=True
    assert upload(client,admin,board,'worksheet',pdf).status_code==503
    assert len(objects)==1


def test_calendar_and_office_documents(client):
    from io import BytesIO
    from zipfile import ZipFile
    admin,_,_,_=setup(client)
    board=client.post(base+'main-workspace',headers=admin).json()
    buf=BytesIO()
    with ZipFile(buf,'w') as z:
        z.writestr('[Content_Types].xml','<Types/>')
        z.writestr('word/document.xml','<document/>')
    url=base+f"media?module=competitions&workspace_id={board['id']}&filename=file.docx"
    assert client.post(url,headers=admin,content=b'other').status_code==415
    key=client.post(url,headers=admin,content=buf.getvalue()).json()['asset_id']
    row=create(client,admin,board,'competitions',summary='دليل',category='scientific',
               competition_key='local-super-pi',event_date='2027-04-10',
               media=[dict(kind='document',asset_id=key)])
    assert state(client,admin,row,'published').status_code==200
    res=client.get('/api/media/'+key)
    assert res.content==buf.getvalue() and 'file.docx' in res.headers['content-disposition']
    result=client.get('/api/platform/competitions/calendar?competition_id=local-super-pi&month=2027-04')
    assert result.status_code==200 and 'cms-'+str(row['id']) in result.text
    assert 'cms-'+str(row['id']) not in client.get('/api/platform/competitions/calendar?competition_id=local-math-tools&month=2027-04').text
