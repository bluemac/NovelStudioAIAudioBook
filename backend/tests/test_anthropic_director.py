"""Anthropic Director integration tests use MockTransport only, never a paid service."""
import json
from uuid import uuid4
import httpx
import pytest

@pytest.fixture
def anthropic_chapter(client,monkeypatch):
    for key,value in {'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','MONTHLY_BUDGET_USD':'50',
        'ANTHROPIC_API_KEY':'fixture-backend-secret','ANTHROPIC_DIRECTOR_MODEL':'fixture-model',
        'ANTHROPIC_DIRECTOR_MAX_TOKENS':'512','ANTHROPIC_DIRECTOR_INPUT_USD_PER_MILLION_TOKENS':'1',
        'ANTHROPIC_DIRECTOR_OUTPUT_USD_PER_MILLION_TOKENS':'2'}.items():monkeypatch.setenv(key,value)
    settings=client.put('/api/providers/preferences',json={'director':'anthropic','voice':'system','image':'mock'})
    assert settings.status_code==200,settings.text
    novel=client.post('/api/novels',json={'title':'Anthropic Director fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'The gate opens.'}).json()
    yield chapter
    assert client.put('/api/providers/preferences',json={}).status_code==200


def test_anthropic_director_requires_approval_and_saves_validated_plan(client,monkeypatch,anthropic_chapter):
    from backend.providers import anthropic_director
    calls=[];original=httpx.Client
    def handler(request):
        calls.append(request);payload=json.loads(request.content)
        assert request.url.host=='api.anthropic.com' and request.url.path=='/v1/messages'
        assert request.headers['x-api-key']=='fixture-backend-secret' and request.headers['anthropic-version']=='2023-06-01'
        assert payload['max_tokens']==512 and 'temperature' not in payload
        assert 'JSON' in payload['system']
        source=json.loads(payload['messages'][0]['content'])
        scenes=[{'index':scene['index'],'description':'A gate opens','visual_prompt':'A gate',
                 'segments':[{'index':segment['index']} for segment in scene['segments']],
                 'facts':[{'category':'location','subject':'gate','content':'The gate opens','excerpt':'The gate opens.'}]} for scene in source['scenes']]
        return httpx.Response(200,json={'content':[{'type':'text','text':json.dumps({'scenes':scenes})}]})
    monkeypatch.setattr(anthropic_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    path=f"/api/chapters/{anthropic_chapter['id']}/paid-analysis";quote=client.get(path+'/estimate').json()
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True};key=str(uuid4())
    assert client.post(path,headers={'Idempotency-Key':key},json={**body,'paid_confirmed':False}).status_code==400
    assert not calls
    result=client.post(path,headers={'Idempotency-Key':key},json=body)
    assert result.status_code==200,result.text
    assert result.json()['status']=='completed' and len(calls)==1
    assert 'fixture-backend-secret' not in result.text and 'fixture-backend-secret' not in client.get('/api/providers/preferences').text
    assert client.get(f"/api/chapters/{anthropic_chapter['id']}/plan-revisions").json()['current_revision']==1
    assert len(client.get(f"/api/chapters/{anthropic_chapter['id']}/continuity-proposals").json())==1
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='completed' and len(calls)==1


def test_anthropic_director_uncertain_request_is_not_reposted(client,monkeypatch,anthropic_chapter):
    from backend.providers import anthropic_director
    calls=[];original=httpx.Client
    def handler(request):calls.append(request);raise httpx.ReadTimeout('fixture',request=request)
    monkeypatch.setattr(anthropic_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    path=f"/api/chapters/{anthropic_chapter['id']}/paid-analysis";quote=client.get(path+'/estimate').json();key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='uncertain'
    assert len(calls)==1


def test_anthropic_director_standard_analysis_never_submits_paid_work(client,monkeypatch,anthropic_chapter):
    from backend.providers import anthropic_director
    monkeypatch.setattr(anthropic_director.httpx,'Client',lambda **kwargs:pytest.fail('Unapproved request must not contact a provider'))
    assert client.post(f"/api/chapters/{anthropic_chapter['id']}/analyze").status_code==502
