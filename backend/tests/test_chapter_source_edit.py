"""Imported source corrections are optimistic and never rewrite production history."""


def test_source_correction_is_saved_and_analyzed_at_new_revision(client):
    novel=client.post('/api/novels',json={'title':'Source editing'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'Draft','text':'Original prose.'}).json()
    path=f"/api/chapters/{chapter['id']}"
    body={'title':'Corrected','text':'“The gate opens,” Mira said.','expected_revision':0}
    saved=client.put(path+'/source',json=body)
    assert saved.status_code==200,saved.text
    assert saved.json()['plan_revision']==1 and saved.json()['text']==body['text']
    assert client.put(path+'/source',json=body).status_code==409
    analyzed=client.post(path+'/analyze?only_if_unplanned=true&expected_revision=1')
    assert analyzed.status_code==200,analyzed.text
    assert any(segment['text']=='The gate opens,' for scene in analyzed.json()['scenes'] for segment in scene['segments'])
    assert client.put(path+'/source',json={**body,'expected_revision':2}).status_code==409
    state=client.get(path+'/plan-revisions').json();assert state['current_revision']==2 and state['plan'] is not None


def test_source_correction_during_analysis_cannot_save_stale_plan(client,monkeypatch):
    from backend.agents.director.director import analyze
    from backend.api import main
    novel=client.post('/api/novels',json={'title':'Concurrent correction'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Old source.'}).json()
    path=f"/api/chapters/{chapter['id']}"
    class Director:
        def analyze(self,*args):
            updated=client.put(path+'/source',json={'title':'One','text':'New source.','expected_revision':0})
            assert updated.status_code==200,updated.text
            return analyze(chapter['id'],'Old source.','fantasy')
    monkeypatch.setattr(main,'configured_director',lambda *args:Director())
    assert client.post(path+'/analyze?expected_revision=0').status_code==409
    saved=client.get(path).json();assert saved['text']=='New source.' and saved['plan'] is None and saved['plan_revision']==1
    assert client.get(f"/api/novels/{novel['id']}/characters").json()==[]


def test_source_correction_rejects_blank_and_unknown_chapters(client):
    assert client.put('/api/chapters/999999/source',json={'title':'One','text':'Story','expected_revision':0}).status_code==404
    novel=client.post('/api/novels',json={'title':'Invalid correction'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Story'}).json()
    assert client.put(f"/api/chapters/{chapter['id']}/source",json={'title':'One','text':'  ','expected_revision':0}).status_code==422


def test_source_correction_blocks_an_active_paid_director_request(client):
    from uuid import uuid4
    from backend.database.db import Session
    from backend.models import PaidDirectorAttempt
    novel=client.post('/api/novels',json={'title':'Active analysis'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Original.'}).json()
    token=str(uuid4())
    with Session() as db:
        db.add(PaidDirectorAttempt(token=token,chapter_id=chapter['id'],estimate_token='a'*64,estimate_micros=100,plan_revision=0,status='intent'));db.commit()
    body={'title':'One','text':'Corrected.','expected_revision':0}
    result=client.put(f"/api/chapters/{chapter['id']}/source",json=body)
    assert result.status_code==409 and 'paid analysis' in result.text
    with Session() as db:db.delete(db.get(PaidDirectorAttempt,token));db.commit()
    assert client.put(f"/api/chapters/{chapter['id']}/source",json=body).status_code==200


def test_source_correction_does_not_rewrite_historical_plan(client):
    from backend.database.db import Session
    from backend.models import PlanRevision
    novel=client.post('/api/novels',json={'title':'Historical plan'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Original.'}).json()
    with Session() as db:db.add(PlanRevision(chapter_id=chapter['id'],version=0,plan_json='{"scenes":[]}'));db.commit()
    result=client.put(f"/api/chapters/{chapter['id']}/source",json={'title':'One','text':'Corrected.','expected_revision':0})
    assert result.status_code==409
    assert client.get(f"/api/chapters/{chapter['id']}").json()['text']=='Original.'
