from uuid import uuid4
from sqlalchemy import select
from app.cms.models import Membership, Content
from test_cms import setup

URL = '/api/cms/content'


def test_lost_response_conflict_and_revocation(client):
    admin, editor, board, uid = setup(client)
    data = dict(title='مسودة', module='worksheet', workspace_id=board['id'],
                payload={'lesson_id':'lesson1-1'}, create_key=str(uuid4()))
    def send(headers=editor, **changes):
        return client.post(URL, headers=headers, json={**data, **changes})
    assert send(create_key='invalid').status_code == 422
    first = send()
    assert first.status_code == 201, first.text
    row = first.json()
    assert 'create_key' not in row
    assert send().json() == row
    assert send(title='مختلف').status_code == 409
    with client.db_sessions() as db:
        assert len(db.scalars(select(Content).where(Content.create_key == data['create_key'])).all()) == 1
    assert send(admin).json()['id'] != row['id']
    path = URL + '/' + str(row['id'])
    change = {k:row[k] for k in ('title','payload','version','workspace_id','module')}
    assert client.put(path, headers=admin, json={**change,'title':'الأحدث'}).status_code == 200
    assert client.put(path, headers=editor, json=change).status_code == 409
    assert send().status_code == 409
    assert client.get(path, headers=admin).json()['title'] == 'الأحدث'
    with client.db_sessions() as db:
        db.delete(db.get(Membership, (board['id'], uid)))
        db.commit()
    assert send().status_code == 403
    assert client.put(path, headers=editor, json={**change,'version':2}).status_code == 403
    assert client.get(path, headers=editor).status_code == 403
    assert client.get(URL+'/999999', headers=admin).status_code == 404
