import base64
import json
import pytest
from backend.providers.openai_realtime_speech import OpenAIRealtimeSpeech

class Socket:
    def __init__(self,transcript='Hello there.',status='completed'):
        self.events=iter([{'type':'session.updated'}, {'type':'response.output_audio.delta','delta':base64.b64encode(b'\0\0'*240).decode()},
                          {'type':'response.output_audio_transcript.done','transcript':transcript}, {'type':'response.done','response':{'status':status}}])
        self.sent=[]
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def send(self,value):self.sent.append(json.loads(value))
    def recv(self,timeout):return json.dumps(next(self.events))

def test_realtime_speech_requires_approval_and_validates_transcript(monkeypatch,tmp_path):
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true');monkeypatch.setenv('OPENAI_API_KEY','fixture')
    calls=[];socket=Socket()
    def connector(url,**kwargs):calls.append((url,kwargs));return socket
    provider=OpenAIRealtimeSpeech()
    with pytest.raises(RuntimeError,match='reservation'):
        provider.synthesize('Hello there.','coral',tmp_path/'denied.wav',lambda:None,authorize=lambda:False,connector=connector)
    assert not calls
    provider.synthesize('Hello there.','coral',tmp_path/'test.wav',lambda:None,authorize=lambda:True,connector=connector,emotion='surprise')
    assert (tmp_path/'test.wav').read_bytes().startswith(b'RIFF')
    assert calls[0][0].startswith('wss://api.openai.com/v1/realtime?')
    assert [event['type'] for event in socket.sent]==['session.update','conversation.item.create','response.create']
    assert 'surprised delivery' in socket.sent[0]['session']['instructions']
    assert socket.sent[1]['item']['content'][0]['text']=='Hello there.'
    mismatch=Socket('Different words.')
    with pytest.raises(RuntimeError,match='changed or omitted'):
        provider.synthesize('Hello there.','coral',tmp_path/'mismatch.wav',lambda:None,authorize=lambda:True,connector=lambda *args,**kwargs:mismatch)
    assert not (tmp_path/'mismatch.wav').exists()

def test_realtime_diagnostics_are_safe_and_reach_worker_history():
    from backend.jobs.worker import provider_failure_boundary
    from backend.providers.openai_realtime_speech import OpenAIRealtimeError
    with pytest.raises(OpenAIRealtimeError, match='changed or omitted'):
        with provider_failure_boundary('voice'):
            raise OpenAIRealtimeError('transcript_mismatch')
    assert 'private' not in str(OpenAIRealtimeError('private-provider-response'))

def test_realtime_speech_disabled_never_connects(monkeypatch,tmp_path):
    monkeypatch.delenv('NOVELSTUDIO_ENABLE_PAID_GENERATION',raising=False)
    with pytest.raises(RuntimeError,match='disabled'):
        OpenAIRealtimeSpeech().synthesize('Hello.','coral',tmp_path/'test.wav',lambda:None,authorize=lambda:True,connector=lambda *a,**k:pytest.fail('must not connect'))

def test_realtime_settings_require_a_positive_estimate_and_valid_voice_map(monkeypatch):
    from backend.providers.openai_realtime_speech import configured_openai_realtime
    monkeypatch.delenv('OPENAI_REALTIME_VOICE_MAP',raising=False)
    monkeypatch.delenv('OPENAI_REALTIME_MAX_COST_USD',raising=False)
    with pytest.raises(ValueError):configured_openai_realtime()
    monkeypatch.setenv('OPENAI_REALTIME_MAX_COST_USD','0.10')
    settings=configured_openai_realtime()
    assert settings.estimate_segment_micros('Hello.')==100000 and len(set(settings.voice_map.values()))==6
    monkeypatch.setenv('OPENAI_REALTIME_VOICE_MAP','{"en-us":"invalid"}')
    with pytest.raises(ValueError):configured_openai_realtime()

def test_openai_episode_requires_approval_and_snapshots_configuration(client,monkeypatch):
    from uuid import uuid4
    from backend.database.db import Session
    from backend.models import Job
    for key,value in {'VOICE_PROVIDER':'openai_realtime','OPENAI_API_KEY':'fixture',
        'OPENAI_REALTIME_MAX_COST_USD':'0.05','MONTHLY_BUDGET_USD':'5',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true'}.items():monkeypatch.setenv(key,value)
    novel=client.post('/api/novels',json={'title':'OpenAI speech'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    path=f"/api/chapters/{chapter['id']}";assert client.post(path+'/analyze').status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    direct=client.put(f"/api/characters/{character['id']}",json={'voice_provider':'openai_realtime','voice_id':'openai:marin','expected_revision':character['revision']})
    assert direct.status_code==200,direct.text
    assert client.put(f"/api/characters/{character['id']}",json={'voice_provider':'system','voice_id':'openai:marin','expected_revision':direct.json()['revision']}).status_code==400
    assert client.get(f"/api/characters/{character['id']}/voice-preview").status_code==403
    assert client.get('/api/providers/status').json()['voice']['status']=='configured'
    quote=client.get(path+'/estimate').json();assert quote['paid_required'] and quote['voice_segment_count']==2
    assert client.post(path+'/jobs',json={}).status_code==400
    data={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':quote['estimate_token']}
    accepted=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json=data)
    assert accepted.status_code==202,accepted.text
    with Session() as db:
        job=db.get(Job,accepted.json()['id']);assert json.loads(job.voice_config)['provider']=='openai_realtime'
        assert 'fixture' not in job.voice_config
        assert json.loads(job.voices_snapshot)['Mira']=='openai:marin'
    assert client.post(f"/api/jobs/{accepted.json()['id']}/cancel").status_code==200


def test_openai_paid_preview_requires_confirmation_and_deduplicates(client,monkeypatch,tmp_path):
    from uuid import uuid4
    from backend.api import main
    from backend.providers.openai_realtime_speech import OpenAIRealtimeVoiceProvider
    from backend.database.db import Session
    from backend.models import PaidVoicePreviewAttempt
    from sqlalchemy import delete
    for key,value in {'VOICE_PROVIDER':'openai_realtime','OPENAI_API_KEY':'fixture',
        'OPENAI_REALTIME_MAX_COST_USD':'0.05','MONTHLY_BUDGET_USD':'5',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true'}.items():monkeypatch.setenv(key,value)
    monkeypatch.setattr(main,'ROOT',tmp_path)
    calls=[]
    def synthesize(self,text,voice,output,emotion,speed,check):
        calls.append((voice,emotion));assert self.authorize();output.write_bytes(b'RIFF-fixture')
    monkeypatch.setattr(OpenAIRealtimeVoiceProvider,'synthesize',synthesize)
    novel=client.post('/api/novels',json={'title':'OpenAI preview'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    path=f"/api/characters/{character['id']}/paid-voice-preview";quote=client.get(path+'/estimate?emotion=fear')
    assert quote.status_code==200,quote.text
    key=str(uuid4());body={'estimate_token':quote.json()['estimate_token'],'max_cost':'1','paid_confirmed':True,'emotion':'fear'}
    assert client.post(path,headers={'Idempotency-Key':key},json={**body,'paid_confirmed':False}).status_code==400
    result=client.post(path,headers={'Idempotency-Key':key},json=body)
    assert result.status_code==200,result.text
    assert client.post(path,headers={'Idempotency-Key':key},json=body).json()['status']=='completed'
    assert len(calls)==1 and calls[0][1]=='fear'
    with Session() as db:db.execute(delete(PaidVoicePreviewAttempt));db.commit()


def test_openai_worker_does_not_resubmit_uncertain_speech(client,monkeypatch,tmp_path):
    from uuid import uuid4
    from sqlalchemy import select
    from backend.database.db import Session
    from backend.jobs import worker
    from backend.models import ProviderAttempt
    for key,value in {'VOICE_PROVIDER':'openai_realtime','OPENAI_API_KEY':'fixture',
        'OPENAI_REALTIME_MAX_COST_USD':'0.05','MONTHLY_BUDGET_USD':'5',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true'}.items():monkeypatch.setenv(key,value)
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    calls=[]
    def fail(self,text,voice,output,check,*,authorize,**kwargs):
        assert authorize();calls.append(voice);raise TimeoutError('Synthetic provider timeout')
    monkeypatch.setattr(OpenAIRealtimeSpeech,'synthesize',fail)
    novel=client.post('/api/novels',json={'title':'OpenAI recovery'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}";assert client.post(path+'/analyze').status_code==200
    quote=client.get(path+'/estimate').json()
    queued=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':quote['estimate_token']})
    assert queued.status_code==202,queued.text
    job=queued.json()['id'];assert worker.claim()==job;worker.execute(job)
    with Session() as db:
        attempt=db.scalar(select(ProviderAttempt).where(ProviderAttempt.job_id==job,ProviderAttempt.category=='voice'))
        assert attempt and attempt.provider=='openai_realtime' and attempt.status=='uncertain'
    assert client.post(f'/api/jobs/{job}/retry').status_code==200
    assert worker.claim()==job;worker.execute(job)
    result=client.get(f'/api/jobs/{job}').json()
    assert result['status']=='failed' and 'automatic resubmission is disabled' in result['error']
    assert len(calls)==1


def test_direct_openai_voice_ids_use_only_supported_voices():
    from backend.providers.openai_realtime_speech import resolve_voice_id,DEFAULT_VOICE_MAP
    assert resolve_voice_id('openai:marin',DEFAULT_VOICE_MAP)=='marin'
    assert resolve_voice_id('openai:not-supported',DEFAULT_VOICE_MAP) is None
    assert resolve_voice_id('en-us',DEFAULT_VOICE_MAP)=='alloy'


def test_openai_worker_saves_response_without_rendering(client,monkeypatch,tmp_path):
    import io
    from pathlib import Path
    from uuid import uuid4
    from PIL import Image
    from sqlalchemy import select
    from backend.database.db import Session
    from backend.jobs import worker
    from backend.models import ProviderAttempt
    for key,value in {'VOICE_PROVIDER':'openai_realtime','OPENAI_API_KEY':'fixture',
        'OPENAI_REALTIME_MAX_COST_USD':'0.05','MONTHLY_BUDGET_USD':'5',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true'}.items():monkeypatch.setenv(key,value)
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    calls=[]
    def synthesize(self,text,voice,output,check,*,authorize,**kwargs):
        assert authorize();calls.append((text,voice));output.write_bytes(b'RIFF-synthetic')
    monkeypatch.setattr(OpenAIRealtimeSpeech,'synthesize',synthesize)
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'synthetic output'))
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    monkeypatch.setattr(worker,'ensure_audio_cache_integrity',lambda *args:None)
    image=io.BytesIO();Image.new('RGB',(64,64),'blue').save(image,format='PNG')
    class ImageProvider:
        def generate(self,prompt,output,check_cancel):output.write_bytes(image.getvalue())
    monkeypatch.setattr(worker,'image_provider',lambda settings:ImageProvider())
    novel=client.post('/api/novels',json={'title':'OpenAI worker fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}";assert client.post(path+'/analyze').status_code==200
    quote=client.get(path+'/estimate').json()
    queued=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':quote['estimate_token']})
    assert queued.status_code==202,queued.text
    job=queued.json()['id'];assert worker.claim()==job;worker.execute(job)
    result=client.get(f'/api/jobs/{job}').json();assert result['status']=='completed',result['error']
    with Session() as db:
        attempt=db.scalar(select(ProviderAttempt).where(ProviderAttempt.job_id==job,ProviderAttempt.category=='voice'))
        assert attempt and attempt.provider=='openai_realtime' and attempt.status=='response_received' and attempt.confirmed_micros is None
    assert calls==[('The gate opens.','alloy')]
