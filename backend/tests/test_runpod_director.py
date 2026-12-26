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


def test_runpod_director_quote_binds_source_and_prices_without_network(monkeypatch):
    from backend.services.costing.director import DirectorPricing, estimate_runpod_director
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    director=RunpodDirector('fixture','fixture/model',256)
    pricing=DirectorPricing(input_micros_per_million_tokens=1000000,output_micros_per_million_tokens=2000000)
    first,batches=estimate_runpod_director(1,'The gate opens.','fantasy',[],director,pricing)
    second,_=estimate_runpod_director(1,'The gate closes.','fantasy',[],director,pricing)
    assert first['request_count']==len(batches)==1 and first['estimated_micros']>0
    assert first['estimate_token']!=second['estimate_token']
    higher,_=estimate_runpod_director(1,'The gate opens.','fantasy',[],director,pricing.model_copy(update={'output_micros_per_million_tokens':3000000}))
    assert higher['estimated_micros']>first['estimated_micros'] and higher['estimate_token']!=first['estimate_token']
    long_a,_=estimate_runpod_director(1,'A'*1000+'x','fantasy',[],director,pricing)
    long_b,_=estimate_runpod_director(1,'A'*1000+'y','fantasy',[],director,pricing)
    assert long_a['estimate_token']!=long_b['estimate_token']
    long_quote,long_batches=estimate_runpod_director(1,'A'*5000,'fantasy',[],director,pricing)
    assert long_quote['request_count']==len(long_batches)==3
    assert long_quote['estimated_micros']>first['estimated_micros']
