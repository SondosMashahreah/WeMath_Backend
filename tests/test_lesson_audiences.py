from test_cms import setup, create, state
from test_games import teacher
from test_activity_checkpoints import student
from test_teams_media import upload
from app.api.studio import published

LESSON='/api/learning/lessons/lesson1-1'
STAFF='/api/platform/teachers/lessons/lesson1-1/resources'


def test_publication_boundaries_and_snapshots(client):
    admin, _, _, _ = setup(client)
    th,_ = teacher(client)
    learner = student(client)
    home = client.post('/api/cms/main-workspace', headers=admin).json()
    assert client.get(STAFF,headers=learner).status_code in (401,403)
    for key in ['plan','worksheet','class_activity','quiz','film','story_video','activity']:
        row = create(client,admin,home,key,lesson_audience='teachers')
        assert state(client,admin,row,'published').status_code == 200
    groups = client.get(STAFF,headers=th).json()['resources']
    assert [r['id'] for r in groups] == ['plan','worksheet','class_activity','quiz','activity','film','story_video']
    assert all(len(r['items']) == 1 for r in groups)
    data = client.get(LESSON,headers=learner).json()
    assert len(data['resources']) == 6 and all('items' not in r for r in data['resources'])
    assert client.get('/api/learning/activities/dashboard',headers=learner).json()['summary']['published'] == 0
    with client.db_sessions() as db:
        assert not published(db,['lesson1-1'])
    row = create(client,admin,home,'quiz')
    live = state(client,admin,row,'published').json()
    update = {k:live[k] for k in ['workspace_id','module','title','payload','version']}
    update['payload']['lesson_audience']='teachers'
    draft = client.put('/api/cms/content/'+str(row['id']),headers=admin,json=update).json()
    def student_quizzes():
        return next(r for r in client.get(LESSON,headers=learner).json()['resources'] if r['id']=='quiz').get('items',[])
    assert len(student_quizzes())==1
    assert state(client,admin,draft,'published').status_code==200
    assert student_quizzes()==[]


def test_board_permissions_and_media(client):
    admin,editor,board,_=setup(client)
    th,_=teacher(client)
    profile=client.get('/api/cms/me',headers=admin).json()
    teams=profile['team_modules']
    assert set(teams['students'])-set(teams['teachers'])=={'game'}
    assert set(teams['teachers'])-set(teams['students'])=={'plan','class_activity'}
    for kind,key in [('students','plan'),('teachers','game')]:
        assert client.post('/api/cms/workspaces', headers=admin,json={
            'name':'قسم','team_type':kind,'modules':[key]}).status_code==422
    assert client.post('/api/cms/content',headers=editor,json={
        'workspace_id':board['id'],'title':'تدريب','module':'quiz','payload':{'lesson_audience':'teachers'}}).status_code==422
    teacher_board=client.post('/api/cms/workspaces',headers=admin,json={
        'name':'فريق المعلمين','team_type':'teachers','modules':teams['teachers']}).json()
    key=upload(client,admin,teacher_board).json()['asset_id']
    row=create(client,admin,teacher_board,'story_video',media=[{'asset_id':key,'kind':'image','alt':'رسم'}])
    live=state(client,admin,row,'published').json()
    url='/api/platform/teachers/lesson-media/'+key
    assert client.get('/api/media/'+key).status_code==404
    assert client.get(url).status_code in (401,403)
    assert client.get(url,headers=th).status_code==200
    assert state(client,admin,live,'archived').status_code==200
    assert client.get(url,headers=th).status_code==404
