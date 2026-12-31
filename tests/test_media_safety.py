from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException
from app.cms import antivirus
from app.cms.models import MediaAsset
from app.core.config import settings
from scripts.media_review import candidates
from test_cms import setup, create, state
from test_teams_media import upload, PNG


@pytest.mark.parametrize('verdict,status', [(b'stream: OK\0',200),(b'stream: sample FOUND\0',415),
                                          (b'ERROR\0',503),(b'',503)])
def test_scan_protocol(monkeypatch,verdict,status):
    monkeypatch.setattr(settings,'MEDIA_SCAN_REQUIRED',True)
    conn=MagicMock()
    conn.__enter__.return_value=conn
    conn.recv.return_value=verdict
    monkeypatch.setattr(antivirus.socket,'create_connection',lambda *a,**kw:conn)
    if status==200:
        antivirus.scan_bytes(b'abc')
    else:
        with pytest.raises(HTTPException) as exc:
            antivirus.scan_bytes(b'abc')
        assert exc.value.status_code==status
    assert b''.join(c.args[0] for c in conn.sendall.call_args_list)==b'zINSTREAM\0\0\0\0\x03abc\0\0\0\0'


def test_failed_scan_writes_nothing(client,monkeypatch):
    _,editor,board,_=setup(client,['story_video'])
    monkeypatch.setattr(settings,'MEDIA_SCAN_REQUIRED',True)
    def down(*a,**kw):
        raise OSError
    monkeypatch.setattr(antivirus.socket,'create_connection',down)
    assert upload(client,editor,board).status_code==503
    with client.db_sessions() as db:
        assert not db.query(MediaAsset).count()


def test_html_delivery_and_reference_retention(client):
    admin,editor,board,_=setup(client,['story_video'],True)
    path=f"/api/cms/media?workspace_id={board['id']}&module=story_video&filename=lesson.html"
    def post(body):
        return client.post(path,headers={**editor,'Content-Type':'application/octet-stream'},content=body)
    assert post(b'%PDF-1.5<p>file</p>').status_code==415
    assert post(b'\xff<div>').status_code==422
    body=b'<main>We Math</main>'
    file=post(body).json()
    other=post(body).json()
    key=file['asset_id']
    assert other['asset_id']!=key
    url='/api/media/'+key
    assert client.get(url).status_code==404
    assert client.get('/api/cms/media/'+key).status_code==401
    response=client.get('/api/cms/media/'+key,headers=admin)
    assert response.content==body
    assert response.headers['content-type']=='application/octet-stream'
    assert 'sandbox' in response.headers['content-security-policy']
    assert response.headers['content-disposition'].startswith('attachment')
    assert response.headers['x-content-type-options']=='nosniff'
    row=create(client,editor,board,'story_video',media=[dict(asset_id=key,kind='html',alt='',caption='')])
    with client.db_sessions() as db:
        assert not list(candidates(db))
        db.query(MediaAsset).update({MediaAsset.created_at:datetime.now(timezone.utc)-timedelta(days=35)})
        db.commit()
        assert [a.id for a,_ in candidates(db)]==[other['asset_id']]
    live=state(client,editor,row,'published')
    assert live.status_code==200,live.text
    assert client.get(url).content==body
    assert state(client,editor,live.json(),'archived').status_code==200
    assert client.get(url).status_code==404
    with client.db_sessions() as db:
        assert [a.id for a,_ in candidates(db)]==[other['asset_id']]


def test_corrupt_png_rejected_even_with_correct_header_and_trailer():
    from app.cms.upload_policy import check_format
    with pytest.raises(HTTPException) as exc:
        check_format('sample.png','image/png',PNG[:33]+PNG[-12:])
    assert exc.value.status_code == 415
