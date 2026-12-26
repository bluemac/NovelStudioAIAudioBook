"""Paid Director approval/recovery tests use only synthetic HTTP responses."""
import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete

from backend.database.db import Session
from backend.models import PaidDirectorAttempt

@pytest.fixture(autouse=True)
def cleanup_attempts():
    yield
    with Session() as db: db.execute(delete(PaidDirectorAttempt));db.commit()

@pytest.fixture
def configured(client,monkeypatch):
    for key,value in {'MONTHLY_BUDGET_USD':'5','NOVELSTUDIO_ENABLE_PAID_GENERATION':'true',
        'RUNPOD_API_KEY':'fixture','RUNPOD_DIRECTOR_ENDPOINT_ID':'fixture-id',
        'RUNPOD_DIRECTOR_MODEL':'fixture/model','RUNPOD_DIRECTOR_MAX_TOKENS':'512',
        'RUNPOD_DIRECTOR_INPUT_USD_PER_MILLION_TOKENS':'1',
        'RUNPOD_DIRECTOR_OUTPUT_USD_PER_MILLION_TOKENS':'2'}.items():monkeypatch.setenv(key,value)
    novel=client.post('/api/novels',json={'title':'Paid Director fixture'}).json()
    return client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()


def test_paid_director_approval_persists_plan_and_does_not_repeat(client,monkeypatch,configured):
    from backend.providers import runpod_director
    chapter=configured;path=f"/api/chapters/{chapter['id']}/paid-analysis";key=str(uuid4())
    quote=client.get(path+'/estimate').json()
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json={**body,'paid_confirmed':False}).status_code==400
    assert client.post(path,headers={'Idempotency-Key':key},json={**body,'max_cost':'0'}).status_code==400
    calls=[];original=httpx.Client
    def handler(request):
        calls.append(request)
        annotations={'scenes':[{'index':0,'description':'A gate','visual_prompt':'Fantasy gate','segments':[]}]}
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(annotations)}}]})
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    result=client.post(path,headers={'Idempotency-Key':key},json=body)
    assert result.status_code==200,result.text
    assert result.json()['status']=='completed'
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='completed'
    assert len(calls)==1
    assert client.get(f'/api/paid-analyses/{key}').json()['status']=='completed'
    assert client.get(path).json()[0]['token']==key
    revisions=client.get(f"/api/chapters/{chapter['id']}/plan-revisions").json()
    assert revisions['current_revision']==1
    assert client.get('/api/usage').json()['monthly_reserved_micros']>=quote['estimated_micros']


def test_paid_director_lost_response_is_not_reposted(client,monkeypatch,configured):
    from backend.providers import runpod_director
    chapter=configured;path=f"/api/chapters/{chapter['id']}/paid-analysis";key=str(uuid4())
    quote=client.get(path+'/estimate').json();calls=[];original=httpx.Client
    def handler(request):calls.append(request);raise httpx.ReadTimeout('fixture',request=request)
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='uncertain'
    assert len(calls)==1


def test_paid_director_rejects_disabled_or_stale_request(client,monkeypatch,configured):
    from backend.providers import runpod_director
    chapter=configured;path=f"/api/chapters/{chapter['id']}/paid-analysis";key=str(uuid4())
    quote=client.get(path+'/estimate').json()
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:pytest.fail('Denied analysis must not contact a provider'))
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','false')
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==403
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true')
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==409
    with Session() as db: assert db.get(PaidDirectorAttempt,key) is None


def test_runpod_director_standard_analysis_cannot_make_paid_request(client,monkeypatch,configured):
    from backend.providers import runpod_director
    monkeypatch.setenv('DIRECTOR_PROVIDER','runpod')
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:pytest.fail('Ordinary analysis cannot make a paid request'))
    assert client.post(f"/api/chapters/{configured['id']}/analyze").status_code==502


def test_runpod_director_can_be_selected_without_submitting(client,monkeypatch,configured):
    from backend.providers import runpod_director
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:pytest.fail('Settings must not submit a request'))
    try:
        settings=client.get('/api/providers/preferences').json()
        response=client.put('/api/providers/preferences',json={'director':'runpod','expected_revision':settings['revision']})
        assert response.status_code==200,response.text
        assert client.get('/api/health').json()['providers']['director']=='runpod'
        assert client.get('/api/providers/status').json()['director']['status']=='configured'
    finally:
        assert client.put('/api/providers/preferences',json={}).status_code==200


def test_lost_response_after_partial_multi_batch_analysis_is_not_replayed(client,monkeypatch,configured):
    from backend.providers import runpod_director
    from backend.models import Chapter
    with Session() as db:
        chapter=db.get(Chapter,configured['id']);chapter.text='\n\n'.join(f'Scene {i}: '+('A'*700) for i in range(30));db.commit()
    path=f"/api/chapters/{configured['id']}/paid-analysis";key=str(uuid4())
    quote=client.get(path+'/estimate').json();assert quote['request_count']>1
    calls=[];original=httpx.Client
    def handler(request):
        calls.append(request)
        if len(calls)>1: raise httpx.ReadTimeout('fixture',request=request)
        source=json.loads(json.loads(request.content)['messages'][1]['content'])
        items=[{'index':scene['index'],'description':'Scene','visual_prompt':'Fantasy scene','segments':[]} for scene in source['scenes']]
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'scenes':items})}}]})
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='uncertain'
    assert len(calls)==2


def test_paid_analysis_does_not_overwrite_a_newer_plan(client,monkeypatch,configured):
    from backend.providers import runpod_director
    from backend.models import Chapter
    chapter=configured;path=f"/api/chapters/{chapter['id']}/paid-analysis";key=str(uuid4())
    quote=client.get(path+'/estimate').json();original=httpx.Client
    def handler(request):
        with Session() as db:
            row=db.get(Chapter,chapter['id']);row.plan_revision=1;row.plan='{"scenes": []}';db.commit()
        reply={'scenes':[{'index':0,'description':'Gate','visual_prompt':'Gate','segments':[]}]}
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(reply)}}]})
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    assert client.get(f'/api/paid-analyses/{key}').json()['status']=='uncertain'
    with Session() as db:
        saved=db.get(Chapter,chapter['id']);assert saved.plan_revision==1 and saved.plan=='{"scenes": []}'


def test_reviewed_retry_reuses_completed_batches_without_reposting_them(client,monkeypatch,configured):
    from backend.providers import runpod_director
    from backend.models import Chapter,DirectorBatchCache
    with Session() as db:
        chapter=db.get(Chapter,configured['id']);chapter.text='\n\n'.join(f'Scene {i}: '+('A'*700) for i in range(30));db.commit()
    path=f"/api/chapters/{configured['id']}/paid-analysis";quote=client.get(path+'/estimate').json()
    assert quote['request_count']>1
    calls=[];original=httpx.Client;fail_once=True
    def handler(request):
        nonlocal fail_once
        payload=json.loads(request.content);calls.append(payload)
        if len(calls)==2 and fail_once:
            fail_once=False
            raise httpx.ReadTimeout('fixture',request=request)
        source=json.loads(payload['messages'][1]['content'])
        items=[{'index':scene['index'],'description':'Scene','visual_prompt':'Fantasy scene',
                'segments':[{'index':segment['index']} for segment in scene['segments']]} for scene in source['scenes']]
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'scenes':items})}}]})
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    first=str(uuid4());assert client.post(path,headers={'Idempotency-Key':first},json=body).status_code==502
    with Session() as db: assert db.query(DirectorBatchCache).filter_by(chapter_id=configured['id']).count()==1
    assert client.post(path,headers={'Idempotency-Key':first},json=body).json()['status']=='uncertain'
    retry_quote=client.get(path+'/estimate').json();body['estimate_token']=retry_quote['estimate_token']
    result=client.post(path,headers={'Idempotency-Key':str(uuid4())},json=body)
    assert result.status_code==200,result.text
    assert result.json()['status']=='completed'
    assert len(calls)==quote['request_count']+1
    assert calls.count(calls[0])==1 and calls.count(calls[1])==2
    # A later intentional reanalysis is a new revision and must not silently reuse the completed plan's batches.
    next_quote=client.get(path+'/estimate').json()
    next_body={**body,'estimate_token':next_quote['estimate_token'],'expected_revision':next_quote['plan_revision']}
    assert client.post(path,headers={'Idempotency-Key':str(uuid4())},json=next_body).status_code==200
    assert len(calls)==quote['request_count']+1+next_quote['request_count']


def test_invalid_director_batch_is_not_cached(client,monkeypatch,configured):
    from backend.providers import runpod_director
    from backend.models import DirectorBatchCache
    original=httpx.Client
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(
        lambda request:httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'scenes':[{'index':999,'description':'Wrong','visual_prompt':'Wrong'}]})}}]})),**kwargs))
    path=f"/api/chapters/{configured['id']}/paid-analysis";quote=client.get(path+'/estimate').json()
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':str(uuid4())},json=body).status_code==502
    with Session() as db: assert db.query(DirectorBatchCache).filter_by(chapter_id=configured['id']).count()==0


def test_recovery_cache_does_not_cross_runpod_endpoints(client,monkeypatch,configured):
    from backend.providers import runpod_director
    from backend.models import Chapter
    with Session() as db:
        chapter=db.get(Chapter,configured['id']);chapter.text='\n\n'.join(f'Scene {i}: '+('A'*700) for i in range(30));db.commit()
    path=f"/api/chapters/{configured['id']}/paid-analysis";quote=client.get(path+'/estimate').json()
    calls=[];original=httpx.Client
    def handler(request):
        calls.append(request)
        if len(calls)==2: raise httpx.ReadTimeout('fixture',request=request)
        payload=json.loads(request.content);source=json.loads(payload['messages'][1]['content'])
        items=[{'index':scene['index'],'description':'Scene','visual_prompt':'Sky','segments':[]} for scene in source['scenes']]
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'scenes':items})}}]})
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':str(uuid4())},json=body).status_code==502
    monkeypatch.setenv('RUNPOD_DIRECTOR_ENDPOINT_ID','different-endpoint')
    next_quote=client.get(path+'/estimate').json();body['estimate_token']=next_quote['estimate_token']
    result=client.post(path,headers={'Idempotency-Key':str(uuid4())},json=body)
    assert result.status_code==200,result.text
    assert len(calls)==2+next_quote['request_count']
    assert calls[0].url.path.startswith('/v2/fixture-id/') and calls[2].url.path.startswith('/v2/different-endpoint/')


def test_only_one_paid_analysis_can_be_in_flight_per_chapter(client,monkeypatch,configured):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from backend.providers import runpod_director
    path=f"/api/chapters/{configured['id']}/paid-analysis";quote=client.get(path+'/estimate').json()
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    entered=threading.Event();release=threading.Event();calls=[];original=httpx.Client
    def handler(request):
        calls.append(request);entered.set()
        assert release.wait(5)
        payload=json.loads(request.content);source=json.loads(payload['messages'][1]['content'])
        scenes=[{'index':scene['index'],'description':'Scene','visual_prompt':'Sky','segments':[]} for scene in source['scenes']]
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'scenes':scenes})}}]})
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(client.post,path,headers={'Idempotency-Key':str(uuid4())},json=body)
        try:
            assert entered.wait(5)
            second=client.post(path,headers={'Idempotency-Key':str(uuid4())},json=body)
            assert second.status_code==409 and 'may still be running' in second.text
        finally: release.set()
        assert first.result(timeout=5).status_code==200
    assert len(calls)==1


def test_reviewed_abandoned_analysis_does_not_block_a_new_attempt(client,monkeypatch,configured):
    from datetime import datetime,timedelta,timezone
    from backend.providers import runpod_director
    token=str(uuid4())
    with Session() as db:
        db.add(PaidDirectorAttempt(token=token,chapter_id=configured['id'],estimate_token='a'*64,
            estimate_micros=100,plan_revision=0,status='intent',created_at=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(hours=25)))
        db.commit()
    assert client.post(f'/api/usage/exposure/director/{token}/review',json={'checked_provider':True}).status_code==200
    original=httpx.Client
    def handler(request):
        payload=json.loads(request.content);source=json.loads(payload['messages'][1]['content'])
        scenes=[{'index':scene['index'],'description':'Scene','visual_prompt':'Sky','segments':[]} for scene in source['scenes']]
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'scenes':scenes})}}]})
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    path=f"/api/chapters/{configured['id']}/paid-analysis";quote=client.get(path+'/estimate').json()
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':str(uuid4())},json=body).status_code==200


def test_paid_director_saves_source_linked_suggestions_for_review(client,monkeypatch,configured):
    from backend.providers import runpod_director
    calls=[];original=httpx.Client
    def handler(request):
        calls.append(request);payload=json.loads(request.content)
        source=json.loads(payload['messages'][1]['content'])
        scenes=[{'index':scene['index'],'description':'Opening','visual_prompt':'A gate',
                 'segments':[{'index':segment['index']} for segment in scene['segments']],
                 'facts':[{'category':'location','subject':'gate','content':'The gate opens',
                           'excerpt':'The gate opens.'}]} for scene in source['scenes']]
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'scenes':scenes})}}]})
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    path=f"/api/chapters/{configured['id']}/paid-analysis"
    def analyze():
        quote=client.get(path+'/estimate').json()
        body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
        return client.post(path,headers={'Idempotency-Key':str(uuid4())},json=body)
    result=analyze();assert result.status_code==200,result.text
    proposals=client.get(f"/api/chapters/{configured['id']}/continuity-proposals").json()
    assert len(proposals)==1 and proposals[0]['status']=='pending'
    assert proposals[0]['data']['excerpt']=='The gate opens.' and proposals[0]['data']['start_chapter']==1
    assert client.get(f"/api/novels/{configured['novel_id']}/story-facts").json()==[]
    # Reanalysis does not duplicate an identical suggestion or publish it as fact.
    assert analyze().status_code==200
    assert len(client.get(f"/api/chapters/{configured['id']}/continuity-proposals").json())==1
    assert len(calls)==2


def test_paid_analysis_rejects_changed_source_and_does_not_repost(client,monkeypatch,configured):
    from backend.providers import runpod_director
    original_http=httpx.Client;original_analyze=runpod_director.RunpodDirector.analyze;calls=[]
    def handler(request):
        calls.append(request)
        annotations={'scenes':[{'index':0,'description':'A gate','visual_prompt':'Fantasy gate','segments':[]}]}
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(annotations)}}]})
    def corrupt(self,*args,**kwargs):
        plan=original_analyze(self,*args,**kwargs);plan.scenes[0].segments[0].text='Changed source.';return plan
    monkeypatch.setattr(runpod_director.httpx,'Client',lambda **kwargs:original_http(transport=httpx.MockTransport(handler),**kwargs))
    monkeypatch.setattr(runpod_director.RunpodDirector,'analyze',corrupt)
    path=f"/api/chapters/{configured['id']}/paid-analysis";quote=client.get(path+'/estimate').json();key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'expected_revision':quote['plan_revision'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='uncertain'
    assert len(calls)==1
    saved=client.get(f"/api/chapters/{configured['id']}/plan-revisions").json()
    assert saved['current_revision']==0 and saved['plan'] is None
