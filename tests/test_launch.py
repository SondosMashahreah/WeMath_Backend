"""Local launch drills. No requests to hosted storage, n8n or production."""
import base64
import sqlite3
import httpx
import pytest
from sqlalchemy import select
from app.models import User,Role,UserRole
from app.models.learning import StudentProfile
from app.platform.auth import issue_session
from app.platform.models import PlatformEntry
from app.cms.models import Membership,StaffProfile
from app.core.config import settings
from test_coverage import setup_account,create_access_token


def account(client,name,role):
    with client.db_sessions() as db:
        r=db.scalar(select(Role).where(Role.name==role))
        if not r:
            r=Role(name=role)
            db.add(r)
        u=User(username=name,full_name=name,password_hash='fixture')
        db.add(u)
        db.flush()
        db.add(UserRole(user_id=u.id,role_id=r.id))
        if role=='student':
            db.add(StudentProfile(user_id=u.id,grade=1))
        db.commit()
        token=issue_session(db,u)['access_token'] if role=='teacher' else create_access_token(str(u.id))
        return {'Authorization':'Bearer '+token},u.id


def test_portals(client):
    student,sid=account(client,'pupil','student')
    parent,_=account(client,'family','parent')
    teacher,_=account(client,'educator','teacher')
    editor,_=account(client,'staff','content_editor')
    sessions=[student,parent,teacher,editor]
    for i,path in enumerate(['/api/learning/activities/history','/api/parents/children',
                             '/api/platform/teachers/me','/api/cms/me']):
        for j,h in enumerate(sessions):
            response=client.get(path,headers=h)
            assert response.status_code in ((200,) if i==j else (401,403)),(i,j,response.text)
    for report in ('learning','results','progress'):
        assert client.get(f'/api/parents/children/{sid}/{report}',headers=parent).status_code in (403,404)


def test_editor_scope(client):
    admin,allowed,_=setup_account(client)
    other=client.post('/api/cms/main-workspace',headers=admin).json()['id']
    staff,uid=account(client,'entry','content_editor')
    with client.db_sessions() as db:
        db.add_all([Membership(user_id=uid,workspace_id=allowed),StaffProfile(user_id=uid,team_type='students')])
        db.commit()
    body=dict(module='story_video',title='قصة الجمع',workspace_id=allowed,payload=dict(lesson_id='lesson1-1',body='قصة'))
    url='/api/cms/content'
    own=client.post(url,json=body,headers=staff)
    assert own.status_code==201,own.text
    assert client.post(url+'/'+str(own.json()['id'])+'/status',json=dict(status='published',version=1),headers=staff).status_code==403
    body['workspace_id']=other
    assert client.post(url,json=body,headers=staff).status_code==403
    cid=client.post(url,json=body,headers=admin).json()['id']
    for suffix in ('','/timeline','/timeline/1'):
        assert client.get(url+'/'+str(cid)+suffix,headers=staff).status_code==403


def test_media_recovery(client,tmp_path,monkeypatch):
    monkeypatch.setattr(settings,'CMS_STORAGE','database')
    admin,w,_=setup_account(client)
    payload=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
    uploaded=client.post(f'/api/cms/media?workspace_id={w}&module=story_video&filename=one.png',headers=admin,content=payload)
    assert uploaded.status_code==201,uploaded.text
    key=uploaded.json()['asset_id']
    path='/api/media/'+key
    assert client.get(path).status_code==404
    res=client.post('/api/cms/content',headers=admin,json=dict(workspace_id=w,module='story_video',title='قصة',payload=dict(
        lesson_id='lesson1-1',body='تجربة',media=[dict(kind='image',alt='صورة',asset_id=key)])))
    url='/api/cms/content/'+str(res.json()['id'])+'/status'
    assert client.post(url,headers=admin,json=dict(version=1,status='published')).is_success
    assert client.get(path).content==payload
    partial=client.get(path,headers={'Range':'bytes=0-7'})
    assert partial.status_code==206 and partial.content==payload[:8]
    with client.db_sessions() as db,sqlite3.connect(tmp_path/'backup.db') as backup:
        db.connection().connection.driver_connection.backup(backup)
    assert client.post(url,headers=admin,json=dict(version=2,status='archived')).is_success
    assert client.get(path).status_code==404
    with sqlite3.connect(tmp_path/'restored.db') as restored:
        backup.backup(restored)
        assert restored.execute('PRAGMA integrity_check').fetchone()==('ok',)
        assert not restored.execute('PRAGMA foreign_key_check').fetchall()
        assert restored.execute('SELECT data FROM cms_media_assets WHERE id=?',(key,)).fetchone()==(payload,)
        assert restored.execute('SELECT count(*) FROM cms_published_media WHERE asset_id=?',(key,)).fetchone()==(1,)
    backup.close()
    restored.close()


@pytest.mark.parametrize('mode,code',[('ok',200),('timeout',504),('offline',502),('invalid',502),('error',502)])
def test_algo(client,monkeypatch,mode,code):
    from app.ai import openai_chat
    monkeypatch.setattr(openai_chat,'configured',lambda:False)
    if hasattr(settings,'ALGO_LOCAL_MODEL'):
        if mode!='ok':
            pytest.skip('No webhook in the local provider')
        result=client.post('/api/ai/chat',json={'message':'مرحبا'})
        assert result.status_code==200 and result.json()['reply']
        return
    monkeypatch.delenv('ALL_PROXY',raising=False)
    monkeypatch.delenv('all_proxy',raising=False)
    monkeypatch.setattr(settings,'N8N_WEBHOOK_URL','https://example.invalid/')
    monkeypatch.setattr(settings,'N8N_WEBHOOK_SECRET','fixture')
    async def post(self,url,**kwargs):
        if mode=='timeout':
            raise httpx.ReadTimeout('fixture')
        if mode=='offline':
            raise httpx.ConnectError('fixture')
        return httpx.Response(500 if mode=='error' else 200,request=httpx.Request('POST',url),
                             json={} if mode=='invalid' else {'reply':'أهلًا'})
    monkeypatch.setattr(httpx.AsyncClient,'post',post)
    r=client.post('/api/ai/chat',json={'message':'مرحبا'})
    assert r.status_code==code,r.text
    assert 'fixture' not in r.text
    assert any('ء'<=x<='ي' for x in r.text)


def test_demo(client):
    with client.db_sessions() as db:
        db.add(PlatformEntry(id='example',section='initiatives',category='schools',title='تجريبي',
                             summary='تجريبي',body='تجريبي',is_demo=True,published=True))
        db.commit()
    assert client.get('/api/platform/entries?section=initiatives').json()['total']==0
    assert client.get('/api/platform/entries/example').status_code==404


def test_external_restore_inventory(tmp_path):
    from scripts.check_restore import verify
    for path in ('cms/1/a','videos/1/b','teacher/cms/1/c'):
        target=tmp_path/path
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(b'data')
    rows=[('a','1','4','0','supabase'),('b','1','4','2','r2'),('c','1','4','2','teacher')]
    verify(rows,tmp_path)
    target.write_bytes(b'')
    with pytest.raises(ValueError):
        verify(rows,tmp_path)


def test_health_response(client,monkeypatch):
    import app.main as main
    from unittest.mock import MagicMock
    connection=MagicMock()
    monkeypatch.setattr(main,'engine',connection)
    assert client.get('/api/db-health').json()=={'success':True}
    connection.connect.side_effect=RuntimeError('private configuration')
    bad=client.get('/api/db-health')
    assert bad.status_code==503 and 'private configuration' not in bad.text


def test_video_publication(client,monkeypatch,tmp_path):
    import shutil
    import subprocess
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('Optional video fixture needs FFmpeg')
    monkeypatch.setattr(settings,'CMS_STORAGE','database')
    admin,_,_=setup_account(client)
    board=client.post('/api/cms/main-workspace',headers=admin).json()['id']
    src=tmp_path/'short.webm'
    subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=c=green:s=128x96:d=1',
                    '-c:v','libvpx',str(src)],check=True)
    params=dict(workspace_id=board,module='film',filename='short.webm')
    up=client.post('/api/cms/media',params=params,headers=admin,content=src.read_bytes())
    assert up.status_code==201,up.text
    key=up.json()['asset_id']
    route='/api/media/'+key
    assert client.get(route).status_code==404
    row=client.post('/api/cms/content',headers=admin,json=dict(workspace_id=board,module='film',
        title='فيديو الاختبار',payload=dict(lesson_id='lesson1-1',media=[dict(kind='video',asset_id=key)])))
    url='/api/cms/content/'+str(row.json()['id'])+'/status'
    assert client.post(url,headers=admin,json=dict(version=1,status='published')).is_success
    res=client.get(route,headers={'Range':'bytes=0-'})
    assert res.status_code==206 and res.content==src.read_bytes()
    decoded=subprocess.run(['ffprobe','-v','error','-count_frames','-select_streams','v:0',
        '-show_entries','stream=nb_read_frames','-of','csv=p=0','-i','pipe:0'],
        input=res.content,capture_output=True,check=True)
    assert int(decoded.stdout)>0
    assert client.post(url,headers=admin,json=dict(version=2,status='archived')).is_success
    assert client.get(route).status_code==404
