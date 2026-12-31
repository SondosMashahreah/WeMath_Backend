from datetime import date, datetime, timezone
from test_activity_checkpoints import fixture, start, save, student
from test_cms import account, state
from app.activities.family_report import local_time, periods


def linked(client, parent, username):
    r = client.post('/api/parents/children/link', headers=parent,
                    json={'username': username, 'password': 'test-password-123'})
    assert r.status_code == 201, r.text
    return f"/api/parents/children/{r.json()['id']}/learning"


def test_report_is_private_scoped_and_read_only(client):
    admin, content, learner = fixture(client, 'activity')
    parent = account(client, 'guardian')
    other = account(client, 'outsider')
    url = linked(client, parent, 'learner')
    student(client, 'sibling')
    sibling = linked(client, parent, 'sibling')
    assert client.get(url).status_code == 401
    assert client.get(url, headers=learner).status_code == 403
    assert client.get(url, headers=other).status_code == 404
    assert client.get(url+'?view=summary', headers=other).status_code == 404
    assert client.get(url, headers=parent).json()['last'] is None
    row = start(client, learner, content['id'],activity='activity').json()
    save(client, learner, row, complete=True, checkpoint={'answers':{'0':1},'secret':'private'})
    r = client.get(url, headers=parent)
    assert r.status_code == 200, r.text
    assert all(word not in r.text for word in ('checkpoint','private','answers','request_key','password'))
    data = r.json()
    assert data['completed'] == 1 and data['review'][0]['score'] == 0
    assert data['periods']['7']['current']['completions'] == 1
    assert data['last']['kind'] == 'finish'
    assert data['units'][0]['completed'] == 1
    assert client.get(sibling,headers=parent).json()['history'] == []
    short = client.get(url+'?view=summary',headers=parent).json()
    assert short['completed'] == 1 and 'units' not in short
    retry = start(client,learner,content['id'],activity='activity',restart=True).json()
    assert client.get(url,headers=parent).json()['last']['kind'] == 'retry'
    save(client,learner,retry,complete=True)
    data = client.get(url,headers=parent).json()
    assert data['review'] == [] and data['successful'][0]['score'] == 3
    assert [entry['score'] for entry in data['history'] if entry['kind'] == 'finish'] == [3, 0]
    assert data['completed'] == 1 and data['periods']['30']['current']['completions'] == 2
    assert state(client,admin,content,'archived').status_code == 200
    archived = client.get(url, headers=parent).json()
    assert archived['review'] == archived['successful'] == []
    assert [event['kind'] for event in archived['history']] == ['lesson']
    assert 'resource_key' not in archived['history'][0]


def test_local_days_and_equal_windows():
    today = date(2026,12,12)
    midnight = local_time(datetime(2026,12,11,22,0,tzinfo=timezone.utc))
    assert midnight.date() == today
    events = [{'kind':'start','at':midnight}, {'kind':'finish','at':midnight},
              {'kind':'lesson_done','at':midnight.replace(day=5)}]
    week = periods(events,7,today)
    assert week['current']['days'] == 1 and week['current']['lessons'] == 0
    assert week['previous']['lessons'] == 1 and week['previous']['end'] == date(2026,12,5)
    assert periods(events,30,today)['current']['days'] == 2
