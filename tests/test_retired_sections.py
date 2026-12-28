from app.cms.catalog import MODULES, TEAM_MODULES
from app.cms.family import snapshot
from app.cms.teacher_library import validate_teacher


def test_removed_sections(client):
    assert 'student_library' not in MODULES
    assert 'student_library' not in TEAM_MODULES['students']
    for path in ['/api/learning/library', '/api/learning/library/media/test',
                 '/api/community/feed', '/api/community/admin/posts']:
        assert client.get(path).status_code == 404


def test_shared_curriculum_validation(client):
    data = dict(library=dict(book='book1', unit='unit1', lesson='lesson1-1'),
                category='lesson', body='شرح الدرس', summary='شرح')
    with client.db_sessions() as db:
        validate_teacher(db, 't_methods', data)
        snapshot(db, 'parent_lesson', data)
