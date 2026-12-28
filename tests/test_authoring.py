from app.models.learning import StudentProfile
from uuid import uuid4
import pytest
from app.cms.models import PublishedResource
from app.exams.api import BankWrite
from test_coverage import setup_account


@pytest.mark.parametrize("kind", ["quiz", "worksheet"])
def test_long_paper(client, kind):
    headers, _, _ = setup_account(client)
    board = client.post('/api/cms/main-workspace', headers=headers).json()['id']
    questions = [dict(prompt=f'سؤال {i}', options=['أ','ب'], correct=0, points=2) for i in range(101)]
    questions[0].update(drawing='data:image/jpeg;base64,/9j/2Q==', image_alt='مستطيل')
    BankWrite(kind='exam', title='اختبار', workspace_id=board, payload={'questions': questions})
    response = client.post('/api/cms/content', headers=headers, json=dict(
        workspace_id=board, title='تدريب', module=kind,
        payload=dict(lesson_id='lesson1-1', questions=questions)))
    assert response.status_code == 201, response.text[:300]
    row = response.json()
    response = client.post(f"/api/cms/content/{row['id']}/status", headers=headers,
                           json=dict(status='published', version=row['version']))
    assert response.status_code == 200, response.text[:300]
    with client.db_sessions() as db:
        items = db.get(PublishedResource, row['id']).payload['questions']
        assert len(items) == 101
        assert items[0]['drawing'] == questions[0]['drawing'] and items[0]['image_alt'] == 'مستطيل'
        assert all(q.get('points') == (2 if kind == 'quiz' else None) for q in items)
    student, _, uid = setup_account(client, 'student')
    with client.db_sessions() as db:
        db.add(StudentProfile(user_id=uid, grade=1))
        db.commit()
    url = '/api/learning/activities'
    response = client.post(url+'/start', headers=student, json=dict(
        activity=kind, lesson_id='lesson1-1', resource_key=str(row['id']), request_key=str(uuid4())))
    assert response.is_success, response.text[:300]
    attempt = response.json()
    response = client.put(f"{url}/{attempt['id']}", headers=student, json=dict(
        version=attempt['version'], request_key=str(uuid4()), complete=True, active_seconds=15,
        hints_used=0, interactions=101, checkpoint={'answers': {str(i):0 for i in range(101)}}))
    assert response.is_success, response.text[:300]
    result = response.json()['result']
    if kind == 'quiz':
        assert result['score'] == result['max_score'] == 202
    else:
        assert result['kind'] == 'participation' and 'score' not in result


def test_guide_without_summary(client):
    headers, _, _ = setup_account(client)
    board = client.post('/api/cms/main-workspace', headers=headers).json()['id']
    body = 'تدريب منزلي على جمع الأعداد'
    response = client.post('/api/cms/content', headers=headers, json=dict(
        workspace_id=board, title='دليل الأسرة', module='parent_guide',
        payload=dict(category='general', body=body)))
    assert response.status_code == 201, response.text[:300]
    row = response.json()
    response = client.post(f"/api/cms/content/{row['id']}/status", headers=headers,
                           json=dict(status='published', version=row['version']))
    assert response.status_code == 200, response.text[:300]
    assert response.json()['payload']['summary'] == body
