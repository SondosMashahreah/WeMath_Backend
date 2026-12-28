import json
from collections import deque
import httpx
import pytest
from pydantic import SecretStr
from app.ai import openai_chat as provider
from app.platform.models import PlatformEntry
from test_launch import account


@pytest.fixture
def upstream(monkeypatch):
    monkeypatch.delenv('ALL_PROXY',raising=False)
    monkeypatch.delenv('all_proxy',raising=False)
    monkeypatch.setattr(provider.config,'OPENAI_API_KEY',SecretStr('test-only'))
    monkeypatch.setattr(provider.config,'OPENAI_MODEL','gpt-4.1-mini')
    monkeypatch.setattr(provider.config,'ALGO_CALLS_PER_MINUTE',30)
    monkeypatch.setattr(provider.config,'ALGO_CALLS_PER_DAY',300)
    monkeypatch.setattr(provider,'calls',deque())
    out,received=[],[]

    async def post(self,url,headers,json):
        assert url=='https://api.openai.com/v1/chat/completions'
        assert headers['Authorization']=='Bearer test-only'
        assert json['store'] is False
        received.append(json)
        value=out.pop(0)
        if isinstance(value,Exception):
            raise value
        if isinstance(value,httpx.Response):
            return value
        return httpx.Response(200,json={'choices':[{'message':value}]})
    monkeypatch.setattr(httpx.AsyncClient,'post',post)
    return out,received


@pytest.mark.parametrize('role',['student','parent','teacher','visitor'])
def test_roles(client,upstream,role):
    out,received=upstream
    headers=account(client,'test',role)[0] if role!='visitor' else {}
    path='/api/ai/'+(role+'/' if headers else '')+'chat'
    out.append({'content':' أهلًا '})
    response=client.post(path,headers=headers,json={'message':'مرحبا','history':[{'role':'user','content':'سؤال سابق'}]})
    assert response.json()=={'reply':'أهلًا'},response.text
    assert received[0]['messages'][1:]==[{'role':'user','content':'سؤال سابق'},{'role':'user','content':'مرحبا'}]


def test_search(client,upstream):
    out,received=upstream
    with client.db_sessions() as db:
        for name in ['published','demo','hidden','archived']:
            db.add(PlatformEntry(id=name,section='workshops',category='ministry',title=name,summary='ملخص',
                body='excluded',published=name!='hidden',archived=name=='archived',is_demo=name=='demo'))
        db.commit()
    out.extend([{'tool_calls':[{'type':'function','id':'one','function':{
        'name':'find_public_entries','arguments':'{"section":"workshops","q":""}'}}]}, {'content':'نتيجة'}])
    r=client.post('/api/ai/chat',json={'message':'شو في ورشات؟'})
    assert r.json()=={'reply':'نتيجة'},r.text
    assert 'tools' not in received[1]
    assert json.loads(received[1]['messages'][-1]['content'])==[dict(title='published',summary='ملخص',date='')]


@pytest.mark.parametrize('status,output',[(429,429),(401,502),(500,502),(200,502),(0,504)])
def test_errors(client,upstream,status,output):
    out,received=upstream
    out.append(httpx.Response(status,json={'error':{'code':'invalid_api_key','message':'test-only'}})
               if status else httpx.ReadTimeout('test-only'))
    response=client.post('/api/ai/chat',json={'message':'مرحبا'})
    assert response.status_code==output
    assert 'test-only' not in response.text and len(received)==1


def test_limit(client,upstream,monkeypatch):
    monkeypatch.setattr(provider.config,'ALGO_CALLS_PER_DAY',1)
    out,received=upstream
    out.append({'content':'أهلا'})
    for status in [200,429]:
        assert client.post('/api/ai/chat',json={'message':'مرحبا'}).status_code==status
    assert len(received)==1
