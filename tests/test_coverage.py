from sqlalchemy import select
from app.models import User, Role, UserRole
from app.auth.jwt import create_access_token
from app.cms.models import Workspace, Content, PublishedResource
from app.games.models import TeacherGame

URL = '/api/cms/coverage'


def setup_account(client, role='admin'):
    with client.db_sessions() as db:
        u = User(username=role, full_name=role, password_hash='test')
        w = Workspace(name='فريق القصص', team_type='students', modules=['story_video'])
        db.add_all([w, u])
        db.flush()
        db.add(UserRole(user_id=u.id, role_id=db.scalar(select(Role.id).where(Role.name == role))))
        db.commit()
        return {'Authorization': 'Bearer '+create_access_token(str(u.id))}, w.id, u.id


def test_permissions(client):
    headers, _, _ = setup_account(client, 'student')
    assert client.get(URL, headers=headers).status_code == 403
    assert client.post(URL, headers=headers, json={'team': None, 'slots': [
        dict(lesson='lesson1-1', kind='film', previous=None)]}).status_code == 403


def test_assignments(client):
    headers, team, _ = setup_account(client)
    slot = dict(lesson='lesson1-1', kind='story_video', previous=None)
    def assign(slots, target=team):
        return client.post(URL, headers=headers, json={'team':target, 'slots':slots}).status_code
    assert assign([slot, dict(slot, kind='quiz')]) == 422
    assert assign([dict(slot, lesson='missing')]) == 422
    assert client.get(URL, headers=headers).json() == []
    assert assign([slot]) == 200
    assert assign([slot]) == 409
    assert client.get(URL, headers=headers).json()[0]['team'] == team
    assert assign([dict(slot, previous=team)], None) == 200
    assert client.get(URL, headers=headers).json() == []


def test_student_snapshots(client):
    headers, team, uid = setup_account(client)
    with client.db_sessions() as db:
        for kind in ('story_video','story_video','teacher_film'):
            c = Content(workspace_id=team, author_id=uid, title='test', module='story_video',
                        payload={'lesson_id':'lesson1-2'}, status='draft')
            db.add(c)
            db.flush()
            db.add(PublishedResource(content_id=c.id, lesson_id='lesson1-1', resource_type=kind, payload={}))
        db.add(TeacherGame(teacher_id=uid, title='test', grade=1, game={},
                           published_lesson_id='lesson1-1', published_payload={'title':'game'}))
        db.commit()
    cells = {(d['lesson'],d['kind']):d for d in client.get(URL, headers=headers).json()}
    assert len(cells)==3
    assert len(cells['lesson1-1','story_video']['published'])==2
    assert not cells['lesson1-2','story_video']['published']
    assert cells['lesson1-1','game']['games']==1
