"""Paid preview tests use synthetic HTTP only; no provider or rendering is invoked."""
import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete

from backend.database.db import Session
from backend.models import PaidVoicePreviewAttempt
from backend.providers import media


@pytest.fixture(autouse=True)
def cleanup_preview_attempts():
    yield
    with Session() as db:
        db.execute(delete(PaidVoicePreviewAttempt)); db.commit()


@pytest.fixture
def configured(client, monkeypatch, tmp_path):
    from backend.api import main
    for key,value in {'VOICE_PROVIDER':'elevenlabs','MONTHLY_BUDGET_USD':'5',
        'ELEVENLABS_MODEL':'eleven_multilingual_v2','ELEVENLABS_API_KEY':'fixture',
        'ELEVENLABS_COST_PER_1000_CHARACTERS_USD':'0.20','NOVELSTUDIO_ENABLE_PAID_GENERATION':'true',
        'ELEVENLABS_VOICE_MAP':json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)})}.items():
        monkeypatch.setenv(key,value)
    monkeypatch.setattr(main,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Paid preview fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    return client.get(f"/api/novels/{novel['id']}/characters").json()[0]


def test_preview_requires_consent_and_recovers_completed_request(client,monkeypatch,configured):
    from backend.providers import elevenlabs_voice
    character=configured; path=f"/api/characters/{character['id']}/paid-voice-preview"
    quote=client.get(path+'/estimate').json(); key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json={**body,'paid_confirmed':False}).status_code==400
    assert client.post(path,headers={'Idempotency-Key':key},json={**body,'max_cost':'0'}).status_code==400
    assert client.post(path,json=body).status_code==422
    requests=[];original=httpx.Client
    def handler(request):
        requests.append(request)
        return httpx.Response(200,headers={'content-type':'audio/pcm'},content=b'\x00\x00'*240)
    monkeypatch.setattr(elevenlabs_voice.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    created=client.post(path,headers={'Idempotency-Key':key},json=body)
    assert created.status_code==200,created.text
    assert created.json()['status']=='completed'
    assert created.json()['created_at'].endswith('+00:00')
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='completed'
    assert len(requests)==1
    assert client.get(f'/api/paid-voice-previews/{key}').json()['status']=='completed'
    assert client.get(f"/api/characters/{character['id']}/paid-voice-previews").json()[0]['token']==key
    assert client.get(f'/api/paid-voice-previews/{key}/audio').content.startswith(b'RIFF')
    assert client.get('/api/usage').json()['monthly_reserved_micros']>=quote['estimate_micros']


def test_preview_timeout_is_uncertain_and_never_resubmitted(client,monkeypatch,configured):
    from backend.providers import elevenlabs_voice
    character=configured;path=f"/api/characters/{character['id']}/paid-voice-preview"
    quote=client.get(path+'/estimate').json();key=str(uuid4());calls=[];original=httpx.Client
    def handler(request):
        calls.append(request);raise httpx.ReadTimeout('fixture',request=request)
    monkeypatch.setattr(elevenlabs_voice.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='uncertain'
    assert client.get(f'/api/paid-voice-previews/{key}/audio').status_code==404
    assert len(calls)==1


def test_preview_rejects_stale_quote_and_disabled_paid_generation(client,monkeypatch,configured):
    from backend.providers import elevenlabs_voice
    character=configured;path=f"/api/characters/{character['id']}/paid-voice-preview"
    quote=client.get(path+'/estimate').json(); key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    monkeypatch.setattr(elevenlabs_voice.httpx,'Client',lambda **kwargs:pytest.fail('A denied preview must not create a client'))
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','false')
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==403
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true')
    edited=client.put(f"/api/characters/{character['id']}",json={'voice_id':'en-uk-rp','expected_revision':character['revision']})
    assert edited.status_code==200
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==409
    with Session() as db: assert db.get(PaidVoicePreviewAttempt,key) is None


def test_elevenlabs_preview_does_not_claim_unsupported_emotional_control(client,configured):
    path=f"/api/characters/{configured['id']}/paid-voice-preview"
    assert client.get(path+'/estimate?emotion=anger').status_code == 400


def test_runpod_preview_reserves_and_records_remote_id_without_resubmitting(client, monkeypatch, configured):
    from backend.providers import runpod_voice
    character=configured
    monkeypatch.setenv('VOICE_PROVIDER', 'runpod_voice')
    monkeypatch.setenv('RUNPOD_API_KEY', 'fixture')
    monkeypatch.setenv('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD', '0.20')
    monkeypatch.setenv('RUNPOD_VOICE_MAP', json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)}))
    calls=[]
    def synthesize(self, text, voice, output, emotion, speed, check, *, authorize, on_submitted, on_response):
        calls.append((voice,emotion))
        assert authorize()
        on_submitted('synthetic-job')
        on_response({'cost':None})
        output.write_bytes(b'RIFF-test-preview')
    monkeypatch.setattr(runpod_voice.RunpodVoiceProvider, 'synthesize', synthesize)
    path=f"/api/characters/{character['id']}/paid-voice-preview"
    response=client.get(path+'/estimate?emotion=fear'); assert response.status_code==200, response.text
    key=str(uuid4());body={'estimate_token':response.json()['estimate_token'],'max_cost':'1','paid_confirmed':True,'emotion':'fear'}
    assert client.post(path,headers={'Idempotency-Key':key},json={**body,'emotion':'anger'}).status_code==409
    created=client.post(path,headers={'Idempotency-Key':key},json=body)
    assert created.status_code==200,created.text
    assert created.json()['remote_id']=='synthetic-job'
    assert created.json()['status']=='completed'
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='completed'
    assert len(calls)==1 and calls[0][1]=='fear'
    assert client.get(f'/api/paid-voice-previews/{key}/audio').content==b'RIFF-test-preview'


def test_runpod_preview_keeps_remote_id_after_failure(client, monkeypatch, configured):
    from backend.providers import runpod_voice
    monkeypatch.setenv('VOICE_PROVIDER','runpod_voice');monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    monkeypatch.setenv('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('RUNPOD_VOICE_MAP',json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)}))
    calls=[]
    def synthesize(self, text, voice, output, emotion, speed, check, *, authorize, on_submitted, on_response):
        calls.append(voice);on_submitted('synthetic-job');raise TimeoutError('synthetic timeout')
    monkeypatch.setattr(runpod_voice.RunpodVoiceProvider,'synthesize',synthesize)
    path=f"/api/characters/{configured['id']}/paid-voice-preview";quote=client.get(path+'/estimate').json();key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    record=client.get(f'/api/paid-voice-previews/{key}').json()
    assert record['status']=='uncertain' and record['remote_id']=='synthetic-job'
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='uncertain'
    assert len(calls)==1


def test_only_one_paid_preview_can_be_in_flight_per_character(client,monkeypatch,configured):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from backend.providers import elevenlabs_voice
    entered=threading.Event();release=threading.Event();calls=[];original=httpx.Client
    def handler(request):
        calls.append(request);entered.set();assert release.wait(5)
        return httpx.Response(200,headers={'content-type':'audio/pcm'},content=b'\0\0'*240)
    monkeypatch.setattr(elevenlabs_voice.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    path=f"/api/characters/{configured['id']}/paid-voice-preview";quote=client.get(path+'/estimate').json()
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(client.post,path,headers={'Idempotency-Key':str(uuid4())},json=body)
        try:
            assert entered.wait(5)
            second=client.post(path,headers={'Idempotency-Key':str(uuid4())},json=body)
            assert second.status_code==409 and 'may still be running' in second.text
        finally: release.set()
        assert first.result(timeout=5).status_code==200
    assert len(calls)==1


def test_reviewed_abandoned_preview_does_not_block_new_request(client,monkeypatch,configured):
    from datetime import datetime,timedelta,timezone
    from backend.providers import elevenlabs_voice
    token=str(uuid4())
    with Session() as db:
        db.add(PaidVoicePreviewAttempt(token=token,character_id=configured['id'],estimate_token='a'*64,
            estimate_micros=100,status='intent',created_at=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(hours=25)))
        db.commit()
    assert client.post(f'/api/usage/exposure/voice_preview/{token}/review',json={'checked_provider':True}).status_code==200
    original=httpx.Client
    monkeypatch.setattr(elevenlabs_voice.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(
        lambda request:httpx.Response(200,headers={'content-type':'audio/pcm'},content=b'\0\0'*240)),**kwargs))
    path=f"/api/characters/{configured['id']}/paid-voice-preview";quote=client.get(path+'/estimate').json()
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':str(uuid4())},json=body).status_code==200
