"""Offline batch-analysis safeguards; no provider requests or renders."""

def test_unplanned_guard_preserves_existing_plan_and_revisions(client,monkeypatch):
    from backend.api import main
    novel=client.post('/api/novels',json={'title':'Batch analysis'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Hello,” Mira said.'}).json()
    path=f"/api/chapters/{chapter['id']}"
    result=client.post(path+'/analyze?only_if_unplanned=true&expected_revision=0')
    assert result.status_code==200,result.text
    original=client.get(path+'/plan-revisions').json()
    monkeypatch.setattr(main,'configured_director',lambda *args: (_ for _ in ()).throw(AssertionError('must not call director')))
    assert client.post(path+'/analyze?only_if_unplanned=true&expected_revision=1').status_code==409
    assert client.post(path+'/analyze?only_if_unplanned=true&expected_revision=0').status_code==409
    assert client.get(path+'/plan-revisions').json()==original


def test_batch_guard_rejects_paid_director_before_dispatch(client,monkeypatch):
    from backend.api import main
    monkeypatch.setenv('DIRECTOR_PROVIDER','openai')
    monkeypatch.setattr(main,'configured_director',lambda *args: (_ for _ in ()).throw(AssertionError('must not call provider')))
    novel=client.post('/api/novels',json={'title':'Paid director'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A lantern glows.'}).json()
    response=client.post(f"/api/chapters/{chapter['id']}/analyze?only_if_unplanned=true&expected_revision=0")
    assert response.status_code==403 and 'individual' in response.text


def test_ordered_unplanned_analysis_saves_reviewable_plans_and_shared_cast(client):
    from backend.providers.director import preserves_full_source
    from backend.schemas import Plan
    novel=client.post('/api/novels',json={'title':'Batch story'}).json()
    chapters=[]
    for index in range(1,4):
        response=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':index,'title':f'Chapter {index}','text':f'“Signal {index},” Mira said.'})
        assert response.status_code==201,response.text
        chapters.append(response.json())
    for chapter in chapters:
        result=client.post(f"/api/chapters/{chapter['id']}/analyze?only_if_unplanned=true&expected_revision=0")
        assert result.status_code==200,result.text
        assert preserves_full_source(chapter['text'],Plan.model_validate(result.json()))
    stored=client.get(f"/api/novels/{novel['id']}/chapters").json()
    assert all(chapter['status']=='review' and chapter['plan_revision']==1 for chapter in stored)
    people=client.get(f"/api/novels/{novel['id']}/characters").json()
    assert len(people)==1 and people[0]['name']=='Mira' and people[0]['voice_id']


def test_analysis_rejects_a_provider_that_changes_source_before_saving(client,monkeypatch):
    from backend.agents.director.director import analyze
    from backend.api import main
    novel=client.post('/api/novels',json={'title':'Preservation guard'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Original words remain.'}).json()
    class BadDirector:
        def analyze(self,*args):return analyze(chapter['id'],'Different words were added.','fantasy')
    monkeypatch.setattr(main,'configured_director',lambda *args:BadDirector())
    result=client.post(f"/api/chapters/{chapter['id']}/analyze?only_if_unplanned=true&expected_revision=0")
    assert result.status_code==422 and 'no plan was saved' in result.text
    state=client.get(f"/api/chapters/{chapter['id']}/plan-revisions").json()
    assert state['current_revision']==0 and state['plan'] is None
    assert client.get(f"/api/novels/{novel['id']}/characters").json()==[]
