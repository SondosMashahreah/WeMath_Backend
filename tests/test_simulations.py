import pytest
from pydantic import ValidationError
from app.games.schemas import Game, Simulation, LAB_KINDS
from test_games import teacher, new, transition
from test_cms import setup, create, state

@pytest.mark.parametrize('kind', sorted(LAB_KINDS))
def test_simulation_can_publish_without_quiz_items(kind, client):
    admin,_,_,_=setup(client)
    headers,_=teacher(client)
    row=new(client,headers,game={'kind':kind,'simulation':Simulation().model_dump(),'items':[]})
    response=transition(client,headers,row,'review')
    assert response.status_code==200,response.text
    response=transition(client,admin,response.json(),'published',True)
    assert response.status_code==200,response.text
    assert response.json()['game']['simulation']['allow_explore'] is True
    assert response.json()['game']['items']==[]

@pytest.mark.parametrize('kind,config',[
    ('fraction_lab',{'numerator':5,'denominator':3}),
    ('motion_lab',{'start':2,'destination':2}),
    ('area_lab',{'width':9}),
    ('balance_lab',{'unknown':11}),
    ('angle_lab',{'angle':190}),
    ('function_lab',{'slope':4}),
    ('ratio_lab',{'red':0}),
    ('probability_lab',{'trials':100000}),
])
def test_impossible_or_unbounded_simulations_rejected(kind,config):
    with pytest.raises(ValidationError):Game.model_validate({'kind':kind,'simulation':config})


def test_simulation_requires_configuration_and_rejects_arbitrary_code():
    with pytest.raises(ValidationError):Game.model_validate({'kind':'area_lab'})
    with pytest.raises(ValidationError):Game.model_validate({'kind':'function_lab','simulation':{'expression':'eval(x)'}})


def test_cms_simulation_publish_and_legacy_still_supported(client):
    admin,editor,w,_=setup(client,['game'],publish=True)
    row=create(client,editor,w,'game',game={'kind':'area_lab','simulation':{'width':3,'height':2},'items':[]})
    result=state(client,editor,row,'published')
    assert result.status_code==200,result.text
    from app.cms.service import live_resources
    with client.db_sessions() as db:
        items=live_resources(db,'lesson1-1',[{'id':'game'}])[0]['items']
        assert items[0]['game']['simulation']['width']==3
    from test_games import game
    assert Game.model_validate(game('quiz')).kind=='quiz'
