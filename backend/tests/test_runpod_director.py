"""Runpod Director contract tests; no actual provider request is made."""
import json

import httpx
import pytest

from backend.providers.runpod_director import RunpodDirector


def test_runpod_director_uses_documented_chat_endpoint_and_keeps_source(monkeypatch):
    from backend.providers import runpod_director
    original=httpx.Client;sent=[];approved=[]
    monkeypatch.setenv('RUNPOD_API_KEY','synthetic-key')
    monkeypatch.setattr(runpod_director,'paid_generation_enabled',lambda:True)
    def handler(request):
        sent.append(request)
        assert request.url.path=='/v2/fixture-id/openai/v1/chat/completions'
        assert request.headers['authorization']=='Bearer synthetic-key'
        body=json.loads(request.content)
        assert body['max_tokens']==512 and body['response_format']=={'type':'json_object'}
        reply={'scenes':[{'index':0,'description':'A gate opens','visual_prompt':'A gate','segments':[]}]}
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(reply)}}]})
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    director=RunpodDirector('fixture-id','fixture/model',512,lambda payload:approved.append(payload) or True)
    plan=director.analyze(1,'The gate opens.','fantasy')
    assert plan.scenes[0].segments[0].text=='The gate opens.'
    assert len(sent)==len(approved)==1


def test_runpod_director_requires_opt_in_and_does_not_retry(monkeypatch):
    from backend.providers import runpod_director
    original=httpx.Client;calls=[]
    monkeypatch.setenv('RUNPOD_API_KEY','synthetic-key')
    def handler(request):calls.append(request);raise httpx.ReadTimeout('synthetic',request=request)
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    director=RunpodDirector('fixture-id','fixture/model',128,lambda payload:True)
    monkeypatch.setattr(runpod_director,'paid_generation_enabled',lambda:False)
    with pytest.raises(RuntimeError,match='disabled'):director.analyze(1,'The gate opens.','fantasy')
    assert not calls
    monkeypatch.setattr(runpod_director,'paid_generation_enabled',lambda:True)
    denied=RunpodDirector('fixture-id','fixture/model',128,lambda payload:False)
    with pytest.raises(RuntimeError,match='not authorized'):denied.analyze(1,'The gate opens.','fantasy')
    assert not calls
    with pytest.raises(httpx.ReadTimeout):director.analyze(1,'The gate opens.','fantasy')
    assert len(calls)==1
