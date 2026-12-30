"""OpenAI Director integration tests use MockTransport only, never a paid service."""
import json
from uuid import uuid4
import httpx
import pytest

@pytest.fixture
def openai_chapter(client,monkeypatch):
    for key,value in {'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','MONTHLY_BUDGET_USD':'50',
        'OPENAI_API_KEY':'fixture-backend-secret','OPENAI_DIRECTOR_MODEL':'fixture-model',
        'OPENAI_DIRECTOR_MAX_TOKENS':'512','OPENAI_DIRECTOR_INPUT_USD_PER_MILLION_TOKENS':'1',
        'OPENAI_DIRECTOR_OUTPUT_USD_PER_MILLION_TOKENS':'2'}.items():monkeypatch.setenv(key,value)
    settings=client.put('/api/providers/preferences',json={'director':'openai','voice':'system','image':'mock'})
    assert settings.status_code==200,settings.text
    novel=client.post('/api/novels',json={'title':'OpenAI Director fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'The gate opens.'}).json()
    yield chapter
    assert client.put('/api/providers/preferences',json={}).status_code==200


def test_openai_director_requires_approval_and_saves_validated_plan(client,monkeypatch,openai_chapter):
    from backend.providers import openai_director
    calls=[];original=httpx.Client
    def handler(request):
        calls.append(request);payload=json.loads(request.content)
        assert request.url.host=='api.openai.com' and request.url.path=='/v1/chat/completions'
        assert request.headers['authorization']=='Bearer fixture-backend-secret'
        assert payload['max_completion_tokens']==512 and 'temperature' not in payload
        schema=payload['response_format']['json_schema']
        assert schema['strict'] is True
        scene_schema=schema['schema']['properties']['scenes']['items']
        assert {'index','description','visual_prompt','segments'} <= set(scene_schema['required'])
        source=json.loads(payload['messages'][1]['content'])
        scenes=[{'index':scene['index'],'description':'A gate opens','visual_prompt':'A gate',
                 'segments':[{'index':segment['index']} for segment in scene['segments']],
                 'facts':[{'category':'location','subject':'gate','content':'The gate opens','excerpt':'The gate opens.'}]} for scene in source['scenes']]
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'scenes':scenes})}}]})
    monkeypatch.setattr(openai_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    path=f"/api/chapters/{openai_chapter['id']}/paid-analysis";quote=client.get(path+'/estimate').json()
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True};key=str(uuid4())
    assert client.post(path,headers={'Idempotency-Key':key},json={**body,'paid_confirmed':False}).status_code==400
    assert not calls
    result=client.post(path,headers={'Idempotency-Key':key},json=body)
    assert result.status_code==200,result.text
    assert result.json()['status']=='completed' and len(calls)==1
    assert 'fixture-backend-secret' not in result.text and 'fixture-backend-secret' not in client.get('/api/providers/preferences').text
    assert client.get(f"/api/chapters/{openai_chapter['id']}/plan-revisions").json()['current_revision']==1
    assert len(client.get(f"/api/chapters/{openai_chapter['id']}/continuity-proposals").json())==1
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='completed' and len(calls)==1


def test_openai_director_uncertain_request_is_not_reposted(client,monkeypatch,openai_chapter):
    from backend.providers import openai_director
    calls=[];original=httpx.Client
    def handler(request):calls.append(request);raise httpx.ReadTimeout('fixture',request=request)
    monkeypatch.setattr(openai_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    path=f"/api/chapters/{openai_chapter['id']}/paid-analysis";quote=client.get(path+'/estimate').json();key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='uncertain'
    assert len(calls)==1


def test_openai_director_standard_analysis_never_submits_paid_work(client,monkeypatch,openai_chapter):
    from backend.providers import openai_director
    monkeypatch.setattr(openai_director.httpx,'Client',lambda **kwargs:pytest.fail('Unapproved request must not contact a provider'))
    assert client.post(f"/api/chapters/{openai_chapter['id']}/analyze").status_code==502


def test_paid_director_uses_known_cast_for_unquoted_transcript_offline(client,monkeypatch,openai_chapter):
    from backend.providers import openai_director
    from backend.providers.director import preserves_full_source
    from backend.schemas import Plan
    novel=client.post('/api/novels',json={'title':'Unquoted cast fixture'}).json()
    for name in ('Mira','Rowan'):
        assert client.post(f"/api/novels/{novel['id']}/characters",json={'name':name}).status_code==201
    lines=['Mira and Rowan watched the rain from the old bridge.' for _ in range(30)]
    lines[5]='We should leave before the storm arrives.'
    lines[12]='I will follow the river to the gate.'
    source='\n'.join(lines)
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':source}).json()
    original=httpx.Client
    def handler(request):
        payload=json.loads(request.content); data=json.loads(payload['messages'][1]['content'])
        assert {'Mira','Rowan'} <= {x.get('known_cast_canonical') for x in data['story_context']}
        scenes=[]
        for scene in data['scenes']:
            segments=[]
            for segment in scene['segments']:
                value=segment['text']; speaker='Mira' if value==lines[5] else 'Rowan' if value==lines[12] else 'Narrator'
                segments.append({'index':segment['index'],'speaker':speaker,'kind':'dialogue' if speaker!='Narrator' else 'narration'})
            scenes.append({'index':scene['index'],'description':'A storm','visual_prompt':'A bridge','segments':segments})
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'scenes':scenes})}}]})
    monkeypatch.setattr(openai_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    path=f"/api/chapters/{chapter['id']}/paid-analysis";quote=client.get(path+'/estimate').json()
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    response=client.post(path,headers={'Idempotency-Key':str(uuid4())},json=body)
    assert response.status_code==200,response.text
    saved=client.get(f"/api/chapters/{chapter['id']}/plan-revisions").json()['plan']
    plan=Plan.model_validate(saved)
    assert preserves_full_source(source,plan)
    dialogue=[s for scene in plan.scenes for s in scene.segments if s.kind=='dialogue']
    assert [(s.speaker,s.speaker_needs_review) for s in dialogue]==[('Mira',True),('Rowan',True)]
