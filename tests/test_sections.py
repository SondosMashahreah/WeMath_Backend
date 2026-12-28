import base64
from test_coverage import setup_account


def test_sections(client):
    headers, _, _ = setup_account(client)
    board = client.post('/api/cms/main-workspace', headers=headers).json()['id']
    me = client.get('/api/cms/me', headers=headers).json()
    assert me['team_modules']['teachers'] == ['plan','worksheet','class_activity','quiz','activity','film','story_video']
    assert 't_aids' not in me['modules'] and 'parent_home' not in me['modules']

    def publish(module, category, title, **values):
        response = client.post('/api/cms/content',headers=headers,json=dict(workspace_id=board,module=module,
            title=title,payload=dict(category=category,body='تفاصيل المادة', **values)))
        assert response.status_code == 201, response.text[:240]
        row = response.json()
        response = client.post(f"/api/cms/content/{row['id']}/status",headers=headers,
                               json=dict(status='published', version=row['version']))
        assert response.status_code == 200, response.text[:240]
        return response.json()

    def image(module):
        data = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        r = client.post('/api/cms/media',params=dict(workspace_id=board,module=module,filename='event.png'),
                        headers=headers,content=data)
        assert r.status_code == 201, r.text[:240]
        return dict(asset_id=r.json()['asset_id'],kind='image',alt='صورة الإعلان')

    key = 'local-super-pi'
    competition = 'competitions'
    date = '2190-03-11'
    banner = image(competition)
    row = publish(competition,'scientific','المسابقة القادمة',competition_key=key,event_date=date,media=[banner])
    publish(competition,'scientific','السابقة',competition_key=key,event_date='2000-01-01')
    publish(competition,'scientific','الوسائل',competition_key='local-math-tools',event_date=date)
    publish(competition,'international','العالمية',event_date=date)
    publish('workshops','ministry','ورشة الوزارة',event_date=date)
    publish('workshops','universities','لقاء الجامعات',event_date=date)
    for area in ['platform','cms']:
        args = {} if area=='platform' else {'workspace_id':board}
        def calendar(path, category, **filters):
            result = client.get(f'/api/{area}/'+path,headers=headers if args else {},
                                params=dict(month='2190-03',category=category,**args,**filters))
            assert result.status_code==200, result.text[:200]
            return result.json()
        path = 'competitions/events'
        upcoming = calendar(path,'scientific',competition_key=key,mode='upcoming')
        assert upcoming['total']==1 and upcoming['items'][0]['title']=='المسابقة القادمة'
        assert upcoming['days']=={date:1}
        assert calendar(path,'scientific',competition_key=key,mode='past')['items'][0]['title']=='السابقة'
        assert calendar(path,'international')['items'][0]['title']=='العالمية'
        assert calendar('workshops/calendar','ministry')['total']==1
    assert client.get('/api/media/'+banner['asset_id']).status_code==200
    client.post(f"/api/cms/content/{row['id']}/status",headers=headers,json=dict(status='archived',version=row['version'])).raise_for_status()
    assert client.get('/api/platform/competitions/events',params=dict(month='2190-03',category='scientific',competition_key=key)).json()['total']==0
    publish('initiatives','teachers','مبادرة',media=[image('initiatives')])
    publish('initiatives','student_stories','قصة طالب')
    filters = dict(category='teachers')
    assert client.get('/api/cms/content',headers=headers,params=dict(module='initiatives',**filters)).json()['total']==1
    item = client.get('/api/platform/entries',params=dict(section='initiatives',**filters)).json()['items'][0]
    assert item['title']=='مبادرة' and item['details']['media'][0]['kind']=='image'


def test_edit_existing_event(client):
    from datetime import date
    from app.platform.models import PlatformEntry
    headers, _, _ = setup_account(client)
    board = client.post('/api/cms/main-workspace', headers=headers).json()['id']
    key = 'local-super-pi'
    with client.db_sessions() as db:
        db.add(PlatformEntry(id='guide-date', section='competitions', category='scientific',
            event_date=date(2027,2,2), title='جولة أولى', body='معلومات', summary='مسابقة',
            details={'competition_key':key},is_demo=False))
        db.commit()
    query=dict(section='competitions',category='scientific',competition_key=key)
    assert client.get('/api/cms/legacy',headers=headers,params=query).json()['total']==1
    row=client.post('/api/cms/legacy/adopt',headers=headers,json=dict(workspace_id=board,entry_id='guide-date')).json()
    payload=dict(row['payload'],body='المعلومات الجديدة',event_date='2027-03-03')
    url=f"/api/cms/content/{row['id']}"
    changed=client.put(url,headers=headers,json=dict(title=row['title'],module='competitions',
        workspace_id=board,version=row['version'],payload=payload)).json()
    public='/api/platform/entries/guide-date'
    assert client.get(public).json()['body']=='معلومات'
    client.post(url+'/status',headers=headers,json=dict(version=changed['version'],status='published')).raise_for_status()
    assert client.get(public).json()['event_date']=='2027-03-03'
    assert client.get('/api/cms/legacy',headers=headers,params=query).json()['total']==0
    assert client.get('/api/platform/teachers/materials?book=book1').status_code==404
