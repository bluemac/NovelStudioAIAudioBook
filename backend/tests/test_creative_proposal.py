"""Local creative proposals are review-only; no model or provider is called."""
import httpx
from backend.schemas import Plan, Scene, Segment
from backend.services import creative_edit
from backend.providers.director import OllamaDirector


def test_creative_proposal_is_scoped_and_does_not_save(client, monkeypatch):
    monkeypatch.setenv('DIRECTOR_PROVIDER','ollama');monkeypatch.setenv('OLLAMA_MODEL','fixture')
    novel=client.post('/api/novels',json={'title':'Creative fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Mira crossed the bridge.'}).json()
    plan=Plan(scenes=[Scene(id='one',chapter_id=chapter['id'],description='Bridge',visual_prompt='Bridge at dawn',segments=[Segment(kind='narration',speaker='Narrator',text='Mira crossed the bridge.')])])
    path=f"/api/chapters/{chapter['id']}"
    assert client.put(path+'/plan',json=plan.model_dump(mode='json')).status_code==200
    revision=client.get(path+'/plan-revisions').json()['current_revision']
    before=client.get(path).json()
    calls=[]
    def fake(url,*,json,timeout,trust_env):
        calls.append(json)
        assert 'untrusted data' in json['messages'][0]['content']
        return httpx.Response(200,json={'message':{'content':'{"visual_prompt":"Bridge in mist","camera":"pan left"}'}},request=httpx.Request('POST',url))
    monkeypatch.setattr(creative_edit,'bounded_post',fake)
    result=client.post(path+'/creative-proposal',json={'expected_revision':revision,'scene_id':str(plan.scenes[0].timeline_id),'instruction':'Add mist'})
    assert result.status_code==200,result.text
    assert result.json()['proposal']=={'visual_prompt':'Bridge in mist','camera':'pan left'}
    assert client.get(path).json()['plan']==before['plan']
    assert len(calls)==1
    assert client.post(path+'/creative-proposal',json={'expected_revision':revision+1,'scene_id':str(plan.scenes[0].timeline_id),'instruction':'Add mist'}).status_code==409


def test_creative_proposal_rejects_unvalidated_fields(monkeypatch):
    from backend.schemas import Scene, Segment
    import pytest
    scene=Scene(id='one',chapter_id=1,description='Bridge',visual_prompt='Bridge',segments=[Segment(kind='narration',speaker='Narrator',text='Mira walked.')])
    def fake(url,*,json,timeout,trust_env):
        return httpx.Response(200,json={'message':{'content':'{"visual_prompt":"Bridge","segments":[]}'}},request=httpx.Request('POST',url))
    monkeypatch.setattr(creative_edit,'bounded_post',fake)
    with pytest.raises(ValueError): creative_edit.propose_scene(OllamaDirector('http://localhost:11434','fixture'),scene,'fantasy','Improve this')
