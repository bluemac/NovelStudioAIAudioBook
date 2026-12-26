"""Offline-only contract checks; no sound service or rendering is invoked."""
import httpx
import pytest

from backend.providers.sound.elevenlabs import ElevenLabsSoundProvider


def test_elevenlabs_sound_posts_only_after_approval(monkeypatch, tmp_path):
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true')
    monkeypatch.setenv('ELEVENLABS_API_KEY','fixture')
    calls=[]; original=httpx.Client
    def handler(request):
        calls.append(request)
        return httpx.Response(200,headers={'content-type':'audio/pcm'},content=b'\0\0'*20)
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    provider=ElevenLabsSoundProvider();target=tmp_path/'fixture.wav'
    with pytest.raises(RuntimeError,match='approved'):
        provider.generate('Wind in a forest',2,target,lambda:False,lambda:None)
    assert not calls
    provider.generate('Wind in a forest',2,target,lambda:True,lambda:None)
    assert len(calls)==1 and calls[0].url.path=='/v1/sound-generation'
    assert b'eleven_text_to_sound_v3' in calls[0].content
    assert target.read_bytes().startswith(b'RIFF')


def test_elevenlabs_sound_timeout_does_not_retry(monkeypatch,tmp_path):
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true');monkeypatch.setenv('ELEVENLABS_API_KEY','fixture')
    calls=[]; original=httpx.Client
    def handler(request):
        calls.append(request);raise httpx.ReadTimeout('fixture',request=request)
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    with pytest.raises(httpx.ReadTimeout):
        ElevenLabsSoundProvider().generate('Rain',1,tmp_path/'missing.wav',lambda:True,lambda:None)
    assert len(calls)==1


@pytest.fixture
def sound_project(client,monkeypatch,tmp_path):
    from sqlalchemy import delete
    from backend.api import main
    from backend.database.db import Session
    from backend.models import PaidSoundAttempt
    for key,value in {'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','MONTHLY_BUDGET_USD':'5',
                      'ELEVENLABS_SOUND_ESTIMATE_PER_REQUEST_USD':'0.10','ELEVENLABS_API_KEY':'fixture'}.items():
        monkeypatch.setenv(key,value)
    monkeypatch.setattr(main,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Sound fixture'}).json()
    yield novel['id']
    with Session() as db: db.execute(delete(PaidSoundAttempt));db.commit()


def test_paid_sound_requires_approval_and_is_idempotent(client,monkeypatch,sound_project):
    from uuid import uuid4
    calls=[];original=httpx.Client
    def handler(request):
        calls.append(request);return httpx.Response(200,headers={'content-type':'audio/pcm'},content=b'\0\0'*20)
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    base=f'/api/novels/{sound_project}/sounds';data={'name':'Rain','prompt':'Rain on stone','duration':2}
    quote=client.post(base+'/paid-estimate',json=data);assert quote.status_code==200,quote.text
    key=str(uuid4());body={**data,'estimate_token':quote.json()['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(base+'/generate-paid',headers={'Idempotency-Key':key},json={**body,'paid_confirmed':False}).status_code==400
    assert client.post(base+'/generate-paid',headers={'Idempotency-Key':key},json={**body,'prompt':'Wind'}).status_code==409
    assert not calls
    response=client.post(base+'/generate-paid',headers={'Idempotency-Key':key},json=body)
    assert response.status_code==200,response.text
    assert response.json()['status']=='completed' and response.json()['sound_id']
    assert response.json()['created_at'].endswith('+00:00')
    assert client.post(base+'/generate-paid',headers={'Idempotency-Key':key},json=body).json()==response.json()
    assert client.get(f'/api/paid-sound-attempts/{key}').json()==response.json()
    assert client.get(base).json()[0]['source_type']=='elevenlabs'
    assert client.get('/api/usage').json()['monthly_reserved_micros']>=100000
    assert len(calls)==1
    # The saved sound can be selected by a scene and snapshotted into an
    # episode job without executing the worker or rendering media.
    chapter=client.post(f'/api/novels/{sound_project}/chapters',json={'title':'One','number':1,'text':'Rain falls.'}).json()
    chapter_path=f"/api/chapters/{chapter['id']}"
    plan=client.post(chapter_path+'/analyze').json()
    plan['scenes'][0]['sound_cues']=[{'asset_id':response.json()['sound_id'],'offset':0,'volume':0.4}]
    assert client.put(chapter_path+'/plan',json=plan).status_code==200
    queued=client.post(chapter_path+'/jobs',json={'resolution':'preview'})
    assert queued.status_code==202,queued.text
    from backend.models import Job
    from backend.database.db import Session
    import json
    with Session() as db:
        job=db.get(Job,queued.json()['id'])
        paths=json.loads(job.sound_snapshot)
        job.status='cancelled';db.commit()
    assert str(response.json()['sound_id']) in paths
    # Prior-month unknown charges stay reserved until explicitly reviewed;
    # review must not falsely claim the provider's charge is confirmed.
    from datetime import datetime
    from backend.models import PaidSoundAttempt
    with Session() as db:
        db.get(PaidSoundAttempt,key).created_at=datetime(2000,1,1);db.commit()
    before=client.get('/api/usage').json()['monthly_reserved_micros']
    reviewed=client.post(f'/api/usage/exposure/sound/{key}/review',json={'checked_provider':True})
    assert reviewed.status_code==200 and reviewed.json()['confirmed_charge'] is False
    assert client.get('/api/usage').json()['monthly_reserved_micros']==before-100000


def test_paid_sound_uncertain_response_is_not_resubmitted(client,monkeypatch,sound_project):
    from uuid import uuid4
    calls=[];original=httpx.Client
    def handler(request):
        calls.append(request);raise httpx.ReadTimeout('fixture',request=request)
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    base=f'/api/novels/{sound_project}/sounds';data={'name':'Rain','prompt':'Rain','duration':2}
    quote=client.post(base+'/paid-estimate',json=data).json();key=str(uuid4())
    body={**data,'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(base+'/generate-paid',headers={'Idempotency-Key':key},json=body).status_code==502
    assert client.post(base+'/generate-paid',headers={'Idempotency-Key':key},json=body).json()['status']=='uncertain'
    assert len(calls)==1


def test_paid_sound_monthly_budget_blocks_before_submission(client,monkeypatch,sound_project):
    from uuid import uuid4
    monkeypatch.setenv('MONTHLY_BUDGET_USD','0.05')
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:pytest.fail('Budget rejection must not contact a provider'))
    base=f'/api/novels/{sound_project}/sounds';data={'name':'Rain','prompt':'Rain','duration':2}
    quote=client.post(base+'/paid-estimate',json=data).json()
    body={**data,'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(base+'/generate-paid',headers={'Idempotency-Key':str(uuid4())},json=body).status_code==400


def test_concurrent_paid_sounds_are_blocked_across_clients(client,monkeypatch,sound_project):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4
    entered=threading.Event();release=threading.Event();calls=[];original=httpx.Client
    def handler(request):
        calls.append(request);entered.set();assert release.wait(5)
        return httpx.Response(200,headers={'content-type':'audio/pcm'},content=b'\0\0'*20)
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    base=f'/api/novels/{sound_project}/sounds';data={'name':'Rain','prompt':'Rain','duration':2}
    quote=client.post(base+'/paid-estimate',json=data).json()
    body={**data,'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(client.post,base+'/generate-paid',headers={'Idempotency-Key':str(uuid4())},json=body)
        try:
            assert entered.wait(5)
            second=client.post(base+'/generate-paid',headers={'Idempotency-Key':str(uuid4())},json=body)
            assert second.status_code==409 and 'may still be running' in second.text
        finally: release.set()
        assert first.result(timeout=5).status_code==200
    assert len(calls)==1


def test_reviewed_abandoned_sound_does_not_block_new_request(client,monkeypatch,sound_project):
    from datetime import datetime,timedelta,timezone
    from uuid import uuid4
    from backend.database.db import Session
    from backend.models import PaidSoundAttempt
    token=str(uuid4())
    with Session() as db:
        db.add(PaidSoundAttempt(token=token,novel_id=sound_project,estimate_token='a'*64,estimate_micros=100000,
            status='intent',created_at=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(hours=25)))
        db.commit()
    assert client.post(f'/api/usage/exposure/sound/{token}/review',json={'checked_provider':True}).status_code==200
    original=httpx.Client
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(
        lambda request:httpx.Response(200,headers={'content-type':'audio/pcm'},content=b'\0\0'*20)),**kwargs))
    base=f'/api/novels/{sound_project}/sounds';data={'name':'Rain','prompt':'Rain','duration':2}
    quote=client.post(base+'/paid-estimate',json=data).json()
    body={**data,'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(base+'/generate-paid',headers={'Idempotency-Key':str(uuid4())},json=body).status_code==200
