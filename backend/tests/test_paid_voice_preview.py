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


def test_runpod_preview_retrieves_existing_remote_job_without_new_submission(client,monkeypatch,configured):
    from backend.providers import runpod_voice
    from backend.models import Character
    monkeypatch.setenv('VOICE_PROVIDER','runpod_voice');monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    monkeypatch.setenv('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('RUNPOD_VOICE_MAP',json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)}))
    calls=[]
    def synthesize(self,text,voice,output,emotion,speed,check,*,authorize=None,remote_id=None,on_submitted=None,on_response=None):
        calls.append((text,voice,emotion,remote_id,dict(self.voice_map)))
        if remote_id is None:
            on_submitted('synthetic-job');raise TimeoutError('synthetic timeout')
        assert remote_id=='synthetic-job';check();output.write_bytes(b'RIFF-test-preview')
    monkeypatch.setattr(runpod_voice.RunpodVoiceProvider,'synthesize',synthesize)
    path=f"/api/characters/{configured['id']}/paid-voice-preview";quote=client.get(path+'/estimate?emotion=fear').json();key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True,'emotion':'fear'}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    before=client.get(f'/api/paid-voice-previews/{key}').json()
    assert before['status']=='uncertain' and before['can_resume'] is True and before['remote_id']=='synthetic-job'
    assert 'request_snapshot' not in before and 'voice_map' not in before
    # Changed voice assignments do not alter the saved request being retrieved.
    with Session() as db:
        character=db.get(Character,configured['id']);character.voice_id=media.VOICES[-1];db.commit()
    monkeypatch.setenv('RUNPOD_VOICE_MAP',json.dumps({name:'changed-voice' for name in media.VOICES}))
    resumed=client.post(f'/api/paid-voice-previews/{key}/resume')
    assert resumed.status_code==200,resumed.text
    assert resumed.json()['status']=='completed' and resumed.json()['can_resume'] is False
    assert len(calls)==2 and calls[0][3] is None and calls[1][3]=='synthetic-job'
    assert calls[0][:3]==calls[1][:3] and calls[0][4]==calls[1][4]
    assert client.get(f'/api/paid-voice-previews/{key}/audio').content==b'RIFF-test-preview'
    assert client.post(f'/api/paid-voice-previews/{key}/resume').json()['status']=='completed'
    assert len(calls)==2


def test_unknown_or_legacy_preview_cannot_be_resubmitted_by_recovery(client,configured):
    key=str(uuid4())
    with Session() as db:
        db.add(PaidVoicePreviewAttempt(token=key,character_id=configured['id'],estimate_token='a'*64,
            estimate_micros=100,status='uncertain',remote_id='synthetic-job'))
        db.commit()
    assert client.get(f'/api/paid-voice-previews/{key}').json()['can_resume'] is False
    response=client.post(f'/api/paid-voice-previews/{key}/resume')
    assert response.status_code==409 and 'snapshot' in response.text


def test_preview_retrieval_lease_blocks_concurrent_recovery_and_review(client,monkeypatch,configured):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from backend.providers import runpod_voice
    monkeypatch.setenv('VOICE_PROVIDER','runpod_voice');monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    monkeypatch.setenv('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('RUNPOD_VOICE_MAP',json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)}))
    entered=threading.Event();release=threading.Event();calls=[]
    def synthesize(self,text,voice,output,emotion,speed,check,*,authorize=None,remote_id=None,on_submitted=None,on_response=None):
        calls.append(remote_id)
        if remote_id is None: on_submitted('existing-job');raise TimeoutError('synthetic timeout')
        entered.set();assert release.wait(5);check();output.write_bytes(b'RIFF-test-preview')
    monkeypatch.setattr(runpod_voice.RunpodVoiceProvider,'synthesize',synthesize)
    path=f"/api/characters/{configured['id']}/paid-voice-preview";quote=client.get(path+'/estimate').json();key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(client.post,f'/api/paid-voice-previews/{key}/resume')
        try:
            assert entered.wait(5)
            status=client.get(f'/api/paid-voice-previews/{key}').json()
            assert status['recovery_in_progress'] is True and status['can_resume'] is False
            assert client.post(f'/api/paid-voice-previews/{key}/resume').status_code==409
            assert client.post(f'/api/usage/exposure/voice_preview/{key}/review',json={'checked_provider':True}).status_code==409
            assert client.post(path,headers={'Idempotency-Key':str(uuid4())},json=body).status_code==409
        finally:release.set()
        assert first.result(timeout=5).status_code==200
    assert calls==[None,'existing-job']


def test_stale_runpod_preview_intent_can_retrieve_known_job(client,monkeypatch,configured):
    from datetime import datetime,timedelta,timezone
    from backend.providers import runpod_voice
    monkeypatch.setenv('VOICE_PROVIDER','runpod_voice');monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    monkeypatch.setenv('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('RUNPOD_VOICE_MAP',json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)}))
    calls=[]
    def synthesize(self,text,voice,output,emotion,speed,check,*,authorize=None,remote_id=None,on_submitted=None,on_response=None):
        calls.append(remote_id)
        if remote_id is None:on_submitted('old-job');raise TimeoutError('simulated interruption')
        output.write_bytes(b'RIFF-test-preview')
    monkeypatch.setattr(runpod_voice.RunpodVoiceProvider,'synthesize',synthesize)
    path=f"/api/characters/{configured['id']}/paid-voice-preview";quote=client.get(path+'/estimate').json();key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    with Session() as db:
        attempt=db.get(PaidVoicePreviewAttempt,key);attempt.status='intent'
        attempt.created_at=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(minutes=31);db.commit()
    assert client.get(f'/api/paid-voice-previews/{key}').json()['can_resume'] is True
    assert client.post(f'/api/paid-voice-previews/{key}/resume').json()['status']=='completed'
    assert calls==[None,'old-job']


def test_recovery_commits_previously_written_valid_preview_without_provider_call(client,monkeypatch,configured,tmp_path):
    import io,wave
    from backend.providers import runpod_voice
    monkeypatch.setenv('VOICE_PROVIDER','runpod_voice');monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    monkeypatch.setenv('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('RUNPOD_VOICE_MAP',json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)}))
    calls=[]
    def synthesize(self,text,voice,output,emotion,speed,check,*,authorize=None,remote_id=None,on_submitted=None,on_response=None):
        calls.append(remote_id)
        if remote_id is None:on_submitted('old-job');raise TimeoutError('simulated interruption')
        pytest.fail('A completed local preview must not be fetched again')
    monkeypatch.setattr(runpod_voice.RunpodVoiceProvider,'synthesize',synthesize)
    path=f"/api/characters/{configured['id']}/paid-voice-preview";quote=client.get(path+'/estimate').json();key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    buffer=io.BytesIO()
    with wave.open(buffer,'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(24000);wav.writeframes(b'\0\0'*240)
    target=tmp_path/'cache'/f'paid-preview-{key}.wav';target.write_bytes(buffer.getvalue())
    assert client.post(f'/api/paid-voice-previews/{key}/resume').json()['status']=='completed'
    assert calls==[None] and client.get(f'/api/paid-voice-previews/{key}/audio').content==buffer.getvalue()


def test_failed_retrieval_releases_lease_and_reuses_same_remote_job(client,monkeypatch,configured):
    from backend.providers import runpod_voice
    monkeypatch.setenv('VOICE_PROVIDER','runpod_voice');monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    monkeypatch.setenv('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('RUNPOD_VOICE_MAP',json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)}))
    calls=[]
    def synthesize(self,text,voice,output,emotion,speed,check,*,authorize=None,remote_id=None,on_submitted=None,on_response=None):
        calls.append(remote_id)
        if remote_id is None:on_submitted('retry-job');raise TimeoutError('submission completed, status lost')
        if len(calls)==2:raise TimeoutError('temporary retrieval failure')
        output.write_bytes(b'RIFF-test-preview')
    monkeypatch.setattr(runpod_voice.RunpodVoiceProvider,'synthesize',synthesize)
    path=f"/api/characters/{configured['id']}/paid-voice-preview";quote=client.get(path+'/estimate').json();key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    assert client.post(f'/api/paid-voice-previews/{key}/resume').status_code==502
    state=client.get(f'/api/paid-voice-previews/{key}').json()
    assert state['status']=='uncertain' and state['can_resume'] is True and state['recovery_in_progress'] is False
    assert client.post(f'/api/paid-voice-previews/{key}/resume').json()['status']=='completed'
    assert calls==[None,'retry-job','retry-job']


def test_runpod_preview_records_provider_charge_separately_from_estimate(client,monkeypatch,configured):
    from backend.providers import runpod_voice
    monkeypatch.setenv('VOICE_PROVIDER','runpod_voice');monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    monkeypatch.setenv('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('RUNPOD_VOICE_MAP',json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)}))
    def synthesize(self,text,voice,output,emotion,speed,check,*,authorize=None,remote_id=None,on_submitted=None,on_response=None):
        on_submitted('charge-job');on_response({'cost':0.25});output.write_bytes(b'RIFF-test-preview')
    monkeypatch.setattr(runpod_voice.RunpodVoiceProvider,'synthesize',synthesize)
    path=f"/api/characters/{configured['id']}/paid-voice-preview";quote=client.get(path+'/estimate').json();key=str(uuid4())
    before=client.get('/api/usage').json()
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    response=client.post(path,headers={'Idempotency-Key':key},json=body)
    assert response.status_code==200,response.text
    assert response.json()['confirmed_micros']==250000 and response.json()['estimate_micros']==quote['estimate_micros']
    usage=client.get('/api/usage').json()
    assert usage['lifetime_known_confirmed_micros']==before['lifetime_known_confirmed_micros']+250000
    assert usage['monthly_unknown_charge_count']==before['monthly_unknown_charge_count']
    assert usage['monthly_reserved_micros']>=before['monthly_reserved_micros']+250000
    item=next(item for item in usage['standalone_attempts'] if item['kind']=='voice_preview' and item['id']==key)
    assert item['confirmed_micros']==250000
    assert client.post(f'/api/usage/exposure/voice_preview/{key}/review',json={'checked_provider':True}).status_code==409


def test_runpod_preview_retains_charge_if_download_fails_and_retries(client,monkeypatch,configured):
    from backend.providers import runpod_voice
    monkeypatch.setenv('VOICE_PROVIDER','runpod_voice');monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    monkeypatch.setenv('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('RUNPOD_VOICE_MAP',json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)}))
    calls=[]
    def synthesize(self,text,voice,output,emotion,speed,check,*,authorize=None,remote_id=None,on_submitted=None,on_response=None):
        calls.append(remote_id)
        if remote_id is None:on_submitted('charge-job');on_response({'cost':0.12});raise TimeoutError('download failed')
        on_response({'cost':0.12});output.write_bytes(b'RIFF-test-preview')
    monkeypatch.setattr(runpod_voice.RunpodVoiceProvider,'synthesize',synthesize)
    path=f"/api/characters/{configured['id']}/paid-voice-preview";quote=client.get(path+'/estimate').json();key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path,headers={'Idempotency-Key':key},json=body).status_code==502
    assert client.get(f'/api/paid-voice-previews/{key}').json()['confirmed_micros']==120000
    assert client.post(f'/api/paid-voice-previews/{key}/resume').json()['confirmed_micros']==120000
    assert calls==[None,'charge-job']


def test_preview_charge_recorded_this_month_remains_reserved_for_an_older_attempt(client,configured):
    from datetime import datetime,timezone
    token=str(uuid4());before=client.get('/api/usage').json()['monthly_reserved_micros']
    with Session() as db:
        db.add(PaidVoicePreviewAttempt(token=token,character_id=configured['id'],estimate_token='a'*64,
            estimate_micros=100000,status='completed',created_at=datetime(2000,1,1),confirmed_micros=250000,
            confirmed_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        db.commit()
    assert client.get('/api/usage').json()['monthly_reserved_micros']==before+250000
    with Session() as db:
        db.get(PaidVoicePreviewAttempt,token).confirmed_at=datetime(2000,1,2);db.commit()
    assert client.get('/api/usage').json()['monthly_reserved_micros']==before


@pytest.mark.parametrize('invalid',[True,-1,'not-a-price',float('inf'),0.0000001])
def test_invalid_provider_preview_cost_is_not_misreported(client,monkeypatch,configured,invalid):
    from backend.providers import runpod_voice
    monkeypatch.setenv('VOICE_PROVIDER','runpod_voice');monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    monkeypatch.setenv('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('RUNPOD_VOICE_MAP',json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)}))
    def synthesize(self,text,voice,output,emotion,speed,check,*,authorize=None,remote_id=None,on_submitted=None,on_response=None):
        on_submitted('cost-job');on_response({'cost':invalid});output.write_bytes(b'RIFF-test-preview')
    monkeypatch.setattr(runpod_voice.RunpodVoiceProvider,'synthesize',synthesize)
    path=f"/api/characters/{configured['id']}/paid-voice-preview";quote=client.get(path+'/estimate').json();key=str(uuid4())
    body={'estimate_token':quote['estimate_token'],'max_cost':'1','paid_confirmed':True}
    response=client.post(path,headers={'Idempotency-Key':key},json=body)
    assert response.status_code==200,response.text
    assert response.json()['confirmed_micros'] is None
