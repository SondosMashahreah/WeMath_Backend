from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.cms import storage
from app.cms.models import Audit
from app.main import app
from app.models import User
from app.models.learning import ParentChild
from app.services import family_commands
from test_phase_one import family, lesson, mcq, path


def account(client, name, role):
    body = dict(full_name=name, username=name, password="local-test-pass", role=role)
    if role == 'student':
        body['grade'] = 1
    response = client.post('/api/auth/register', json=body)
    assert response.status_code == 201, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_family_repeat_and_ownership(client):
    parent = account(client, 'first', 'parent')
    other = account(client, 'second', 'parent')
    account(client, 'child', 'student')
    url = '/api/parents/children/link'
    data = dict(username="child", password="local-test-pass")
    first = client.put(url, json=data, headers=parent)
    assert first.status_code == 200
    assert client.put(url, json=data, headers=parent).json() == first.json()
    assert client.post(url, json=data, headers=parent).status_code == 409
    assert client.put(url, json=data, headers=other).status_code == 409
    assert client.put(url, json={**data, "password": "incorrect"}, headers=parent).status_code == 400
    with client.db_sessions() as db:
        assert db.scalar(select(func.count()).select_from(ParentChild)) == 1
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'family.link')) == 1


def test_rollback_on_failed_audit(client, monkeypatch):
    parent = account(client, 'first', 'parent')
    def fail(*args):
        raise RuntimeError('confidential internal message')
    monkeypatch.setattr(family_commands, 'audit', fail)
    result = client.post('/api/parents/children', headers=parent, json=dict(
        username='child', full_name='Child', password='local-test-pass', grade=1))
    assert result.status_code == 500
    assert 'confidential' not in result.text
    assert result.json()['request_id'] == result.headers['x-request-id']
    with client.db_sessions() as db:
        assert not db.scalar(select(User).where(User.username == 'child'))
        assert not db.scalar(select(ParentChild))


def test_retry_and_stale_version(client, family):
    add, _, _, _, headers = family
    key = add('quiz', questions=[mcq])
    body = dict(lesson_id=lesson, activity='quiz', resource_key=key, request_key=str(uuid4()), restart=True)
    first = client.post(path+'start', headers=headers, json=body).json()
    assert client.post(path+'start', headers=headers, json=body).json()['id'] == first['id']
    url = path + first['id']
    update = dict(version=first['version'], request_key=str(uuid4()), checkpoint={},
                  active_seconds=0, hints_used=0, interactions=1)
    saved = client.put(url, headers=headers, json=update)
    assert saved.status_code == 200
    assert client.put(url, headers=headers, json=update).json()['version'] == saved.json()['version']
    for change in (dict(interactions=2), dict(request_key=str(uuid4()))):
        response = client.put(url, headers=headers, json={**update, **change})
        assert response.status_code == 409 and response.json()['code'] == 'conflict'


def test_errors_and_headers(client):
    for r, status in [(client.get('/api/missing'), 404), (client.post('/api/health'), 405),
                      (client.get('/api/auth/me'), 401),
                      (client.post('/api/auth/login', json={'password':'should-not-echo'}), 422)]:
        assert r.status_code == status
        assert r.headers['x-request-id'] == r.json()['request_id']
        assert r.json()['code'] and 'should-not-echo' not in r.text
        assert r.headers['cache-control'] == 'no-store'
    assert client.get('/api/health').headers['x-api-version'] == '1'


@pytest.mark.parametrize('method,count', [('GET', 2), ('POST', 1)])
def test_transient_storage(client, monkeypatch, method, count):
    monkeypatch.setattr(storage.settings, 'SUPABASE_URL', 'https://test.supabase.co')
    monkeypatch.setattr(storage.settings, 'SUPABASE_SECRET_KEY', 'sb_secret_test')
    monkeypatch.setattr(storage, 'sleep', lambda _: None)
    calls = []
    def request(method, url, **kwargs):
        calls.append(method)
        assert kwargs['timeout'].connect == 5
        if len(calls) == 1:
            raise httpx.ConnectTimeout('private')
        return httpx.Response(200, request=httpx.Request(method, url))
    monkeypatch.setattr(storage.httpx, 'request', request)
    if method == 'GET':
        assert storage.request(method, 'test').status_code == 200
    else:
        with pytest.raises(HTTPException) as exc:
            storage.request(method, 'test')
        assert exc.value.status_code == 504
    assert len(calls) == count


def test_api_documentation():
    spec = app.openapi()
    ops = [op for route in spec['paths'].values() for op in route.values()]
    assert len(ops) == len({op['operationId'] for op in ops})
    assert all(op.get('summary') and op['responses'] for op in ops)
    assert 'put' in spec['paths']['/api/parents/children/link']


def test_idle_upload_timeout():
    import asyncio
    from app.core.uploads import chunks

    class Slow:
        async def stream(self):
            yield b'first'
            await asyncio.sleep(5)
            yield b'late'

    async def read():
        return [part async for part in chunks(Slow(), idle=0.02)]

    with pytest.raises(HTTPException) as result:
        asyncio.run(read())
    assert result.value.status_code == 408


def test_track_validation_rolls_back(client):
    from app.models import CurriculumBook
    with client.db_sessions() as db:
        db.get(CurriculumBook, 'book12').classification_label = 'الأدبي'
        db.commit()
    response = client.post('/api/auth/register', json=dict(
        full_name='Student', username='student12', password='local-test-pass',
        role='student', grade=12, track='invalid'))
    assert response.status_code == 422
    assert 'المسار' in response.json()['detail']
    with client.db_sessions() as db:
        assert db.scalar(select(User).where(User.username == 'student12')) is None
