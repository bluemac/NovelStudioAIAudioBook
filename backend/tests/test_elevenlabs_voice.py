"""Synthetic contract tests; no real provider or media rendering is invoked."""
import wave

import httpx
import pytest

from backend.providers.elevenlabs_voice import ElevenLabsVoiceProvider


def test_worker_voice_reservation_never_reauthorizes_existing_attempt(monkeypatch):
    from backend.jobs import worker
    from backend.providers import media
    from backend.providers.voice import VoiceSettings
    settings = VoiceSettings(provider='elevenlabs', elevenlabs_model='eleven_multilingual_v2',
        elevenlabs_voice_map={name:f'voice-{i}' for i,name in enumerate(media.VOICES)},
        elevenlabs_micros_per_1000_characters=200000)
    calls=[]
    def reserve(job_id, **kwargs):
        calls.append((job_id, kwargs))
        return 42, len(calls)==1
    monkeypatch.setattr(worker, 'begin_attempt', reserve)
    attempts=[]
    assert worker.reserve_paid_voice(1,'0:0','a'*64,settings,'Hello','b'*64,attempts)
    assert attempts==[42] and calls[0][1]['reserve_micros']==1000
    with pytest.raises(RuntimeError,match='automatic resubmission is disabled'):
        worker.reserve_paid_voice(1,'0:0','a'*64,settings,'Hello','b'*64,attempts)
    assert attempts==[42]


def test_worker_never_reposts_uncertain_paid_speech(client, monkeypatch, tmp_path):
    import json
    from uuid import uuid4
    from sqlalchemy import select
    from backend.database.db import Session
    from backend.jobs import worker
    from backend.models import ProviderAttempt
    from backend.providers import elevenlabs_voice, media
    monkeypatch.setenv('VOICE_PROVIDER','elevenlabs')
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    monkeypatch.setenv('ELEVENLABS_MODEL','eleven_multilingual_v2')
    monkeypatch.setenv('ELEVENLABS_API_KEY','fixture')
    monkeypatch.setenv('ELEVENLABS_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('ELEVENLABS_VOICE_MAP',json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)}))
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true')
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Uncertain paid voice'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}"
    assert client.post(path+'/analyze').status_code==200
    estimate=client.get(path+'/estimate').json()
    queued=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':estimate['estimate_token']})
    assert queued.status_code==202,queued.text
    job_id=queued.json()['id']; calls=[]; original=httpx.Client
    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout('synthetic timeout',request=request)
    monkeypatch.setattr(elevenlabs_voice.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    assert worker.claim()==job_id
    worker.execute(job_id)
    assert client.get(f'/api/jobs/{job_id}').json()['status']=='failed'
    with Session() as db:
        attempt=db.scalar(select(ProviderAttempt).where(ProviderAttempt.job_id==job_id,ProviderAttempt.category=='voice'))
        assert attempt and attempt.status=='uncertain' and attempt.reserved_micros>0
    assert client.post(f'/api/jobs/{job_id}/retry').status_code==200
    assert worker.claim()==job_id
    worker.execute(job_id)
    result=client.get(f'/api/jobs/{job_id}').json()
    assert result['status']=='failed' and 'automatic resubmission is disabled' in result['error']
    assert len(calls)==1


def test_paid_voice_worker_saves_response_without_live_calls_or_rendering(client, monkeypatch, tmp_path):
    import io
    import json
    from pathlib import Path
    from uuid import uuid4
    from PIL import Image
    from sqlalchemy import select
    from backend.database.db import Session
    from backend.jobs import worker
    from backend.models import ProviderAttempt
    from backend.providers import elevenlabs_voice, media
    for key,value in {'VOICE_PROVIDER':'elevenlabs','MONTHLY_BUDGET_USD':'5',
        'ELEVENLABS_MODEL':'eleven_multilingual_v2','ELEVENLABS_API_KEY':'fixture',
        'ELEVENLABS_COST_PER_1000_CHARACTERS_USD':'0.20','NOVELSTUDIO_ENABLE_PAID_GENERATION':'true',
        'ELEVENLABS_VOICE_MAP':json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)})}.items():
        monkeypatch.setenv(key,value)
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Synthetic paid voice'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}"
    assert client.post(path+'/analyze').status_code==200
    estimate=client.get(path+'/estimate').json()
    queued=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':estimate['estimate_token']})
    assert queued.status_code==202,queued.text
    job_id=queued.json()['id'];calls=[];original=httpx.Client
    def handler(request):
        calls.append(request)
        return httpx.Response(200,headers={'content-type':'audio/pcm'},content=b'\x00\x00'*240)
    monkeypatch.setattr(elevenlabs_voice.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    def fake_run(args): Path(args[-1]).write_bytes(b'synthetic output')
    monkeypatch.setattr(worker,'run',fake_run)
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    monkeypatch.setattr(worker,'ensure_audio_cache_integrity',lambda *args:None)
    data=io.BytesIO();Image.new('RGB',(64,64),'blue').save(data,format='PNG')
    class ImageProvider:
        def generate(self,prompt,output,check_cancel): output.write_bytes(data.getvalue())
    monkeypatch.setattr(worker,'image_provider',lambda settings:ImageProvider())
    assert worker.claim()==job_id
    worker.execute(job_id)
    result=client.get(f'/api/jobs/{job_id}').json()
    assert result['status']=='completed',result['error']
    with Session() as db:
        attempt=db.scalar(select(ProviderAttempt).where(ProviderAttempt.job_id==job_id,ProviderAttempt.category=='voice'))
        assert attempt and attempt.status=='response_received' and attempt.confirmed_micros is None
    assert len(calls)==1


def test_elevenlabs_contract_uses_authorized_voice_without_speaking_emotion(monkeypatch, tmp_path):
    from backend.providers import elevenlabs_voice as module
    original = httpx.Client; requests=[]; reservations=[]
    def handler(request):
        requests.append(request)
        assert request.url.path == '/v1/text-to-speech/voice-123'
        assert request.url.params['output_format'] == 'pcm_24000'
        assert request.headers['xi-api-key'] == 'synthetic-key'
        assert b'"text":"The gate opens."' in request.content
        assert b'whispering' not in request.content
        return httpx.Response(200,headers={'content-type':'audio/pcm'},content=b'\x00\x00'*240)
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True)
    monkeypatch.setenv('ELEVENLABS_API_KEY','synthetic-key')
    output=tmp_path/'speech.wav'
    provider=ElevenLabsVoiceProvider('eleven_multilingual_v2',{'en-us':'voice-123'},lambda:reservations.append(True) or True)
    provider.synthesize('The gate opens.','en-us',output,'whispering',1.0,lambda:None)
    assert len(requests)==len(reservations)==1
    with wave.open(str(output),'rb') as wav:
        assert (wav.getnchannels(),wav.getsampwidth(),wav.getframerate(),wav.getnframes())==(1,2,24000,240)


def test_elevenlabs_requires_paid_opt_in_and_reservation_before_network(monkeypatch,tmp_path):
    from backend.providers import elevenlabs_voice as module
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:pytest.fail('No network client may be opened'))
    provider=ElevenLabsVoiceProvider('eleven_multilingual_v2',{'en-us':'voice-123'})
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:False)
    with pytest.raises(RuntimeError,match='disabled'):
        provider.synthesize('Hello','en-us',tmp_path/'out.wav','neutral',1,lambda:None)
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True)
    with pytest.raises(RuntimeError,match='reserved'):
        provider.synthesize('Hello','en-us',tmp_path/'out.wav','neutral',1,lambda:None)


def test_elevenlabs_rejects_bad_pcm_without_retry_and_rejects_denied_attempt(monkeypatch, tmp_path):
    from backend.providers import elevenlabs_voice as module
    original=httpx.Client; calls=[]
    def handler(request):
        calls.append(request)
        return httpx.Response(200,headers={'content-type':'audio/pcm'},content=b'\x01')
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True)
    monkeypatch.setenv('ELEVENLABS_API_KEY','synthetic-key')
    output=tmp_path/'out.wav'
    denied=ElevenLabsVoiceProvider('eleven_multilingual_v2',{'en-us':'voice-123'},lambda:False)
    with pytest.raises(RuntimeError,match='not authorized'):
        denied.synthesize('Hello','en-us',output,'neutral',1,lambda:None)
    assert calls==[] and not output.exists()
    accepted=ElevenLabsVoiceProvider('eleven_multilingual_v2',{'en-us':'voice-123'},lambda:True)
    with pytest.raises(RuntimeError,match='invalid PCM'):
        accepted.synthesize('Hello','en-us',output,'neutral',1,lambda:None)
    assert len(calls)==1 and not output.exists()


def test_elevenlabs_settings_are_nonsecret_and_estimates_are_explicit(monkeypatch):
    import json
    from backend.providers import media
    from backend.providers.elevenlabs_voice import configured_elevenlabs_settings
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    monkeypatch.setenv('ELEVENLABS_MODEL','eleven_multilingual_v2')
    monkeypatch.setenv('ELEVENLABS_API_KEY','private-fixture-key')
    monkeypatch.setenv('ELEVENLABS_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('ELEVENLABS_VOICE_MAP',json.dumps({voice:f'fixture-{index}' for index,voice in enumerate(media.VOICES)}))
    settings=configured_elevenlabs_settings()
    assert settings.estimate_segment_micros('A🐉')==600
    assert 'private-fixture-key' not in settings.model_dump_json()
    monkeypatch.setenv('ELEVENLABS_VOICE_MAP','{}')
    with pytest.raises(ValueError): configured_elevenlabs_settings()


def test_paid_voice_job_requires_current_approval_and_preview_remains_blocked(client, monkeypatch):
    import json
    from uuid import uuid4
    from backend.providers import media, voice
    monkeypatch.setenv('VOICE_PROVIDER','elevenlabs')
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    monkeypatch.setenv('ELEVENLABS_MODEL','eleven_multilingual_v2')
    monkeypatch.setenv('ELEVENLABS_API_KEY','private-fixture-key')
    monkeypatch.setenv('ELEVENLABS_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('ELEVENLABS_VOICE_MAP',json.dumps({name:f'fixture-{index}' for index,name in enumerate(media.VOICES)}))
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true')
    settings=voice.configured_voice_settings()
    assert settings.provider=='elevenlabs' and 'private-fixture-key' not in settings.model_dump_json()
    assert client.get('/api/providers/status').json()['voice']['status']=='configured'
    novel=client.post('/api/novels',json={'title':'Blocked paid voice'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    estimate=client.get(f"/api/chapters/{chapter['id']}/estimate").json()
    assert estimate['paid_required'] and estimate['voice_estimated_micros']>0
    assert estimate['estimated_paid_total_micros']==estimate['voice_estimated_micros']
    from backend.database.db import Session
    from backend.models import Character
    with Session() as db:
        db.get(Character,character['id']).voice_id='en-uk-rp';db.commit()
    changed=client.get(f"/api/chapters/{chapter['id']}/estimate").json()
    assert changed['estimate_token']!=estimate['estimate_token']
    assert client.get(f"/api/characters/{character['id']}/voice-preview").status_code==403
    url=f"/api/chapters/{chapter['id']}/jobs"
    assert client.post(url,json={}).status_code==400
    assert client.post(url,headers={'Idempotency-Key':str(uuid4())},json={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':estimate['estimate_token']}).status_code==400
    accepted=client.post(url,headers={'Idempotency-Key':str(uuid4())},json={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':changed['estimate_token']})
    assert accepted.status_code==202,accepted.text
    assert accepted.json()['estimate_micros']==changed['estimated_paid_total_micros']
    assert client.post(f"/api/jobs/{accepted.json()['id']}/cancel").status_code==200


def test_voice_quote_covers_paid_segments_and_speaker_overrides(monkeypatch):
    from backend.agents.director.director import analyze
    from backend.providers import media
    from backend.providers.voice import VoiceSettings
    from backend.services.costing.voice import paid_voice_quote
    mapping={name:f'fixture-{index}' for index,name in enumerate(media.VOICES)}
    paid=VoiceSettings(provider='elevenlabs',elevenlabs_model='eleven_multilingual_v2',
        elevenlabs_voice_map=mapping,elevenlabs_micros_per_1000_characters=200000)
    local=VoiceSettings(provider='system')
    plan=analyze(1,'“Hello,” Mira said.','fantasy')
    result=paid_voice_quote(plan,{'Mira':'en-sc'},{'Mira':1.0},paid,{'Mira':local})
    # Dialogue is local while narration still uses the paid default.
    assert len(result['segments']) == 1
    assert result['segments'][0]['segment_id'] == str(plan.scenes[0].segments[1].id)
    assert result['estimated_micros'] > 0
    assert paid_voice_quote(plan,{}, {},local,{}) == {'segments':[],'estimated_micros':0}
    with pytest.raises(ValueError,match='speed'):
        paid_voice_quote(plan,{'Mira':'en-sc'},{'Mira':1.5},local,{'Mira':paid})


def test_chapter_voice_quote_binds_saved_voice_choices_and_speeds(client, monkeypatch):
    import json
    from backend.database.db import Session
    from backend.models import Chapter, Character
    from backend.providers import media
    from backend.schemas import Plan
    from backend.services.costing.voice import paid_voice_quote_for_chapter
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    monkeypatch.setenv('ELEVENLABS_MODEL','eleven_multilingual_v2')
    monkeypatch.setenv('ELEVENLABS_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('ELEVENLABS_VOICE_MAP',json.dumps({name:f'fixture-{index}' for index,name in enumerate(media.VOICES)}))
    novel=client.post('/api/novels',json={'title':'Paid voice quote'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    plan=Plan.model_validate(client.post(f"/api/chapters/{chapter['id']}/analyze").json())
    with Session() as db:
        record=db.get(Chapter,chapter['id']); character=db.query(Character).filter_by(novel_id=novel['id']).one()
        character.voice_provider='elevenlabs';character.speaking_rate=1.0;db.commit()
        quote,binding=paid_voice_quote_for_chapter(db,record,plan,{'voice':'system','local_config':{}})
        assert len(quote['segments'])==1 and quote['estimated_micros']>0
        assert binding['voices']['Mira']==character.voice_id and binding['rates']['Mira']==1.0
        assert 'ELEVENLABS_API_KEY' not in json.dumps(binding)
        character.speaking_rate=1.3;db.commit()
        with pytest.raises(ValueError,match='speed'):
            paid_voice_quote_for_chapter(db,record,plan,{'voice':'system','local_config':{}})


def test_character_paid_override_requires_combined_approval(client, monkeypatch):
    import json
    from uuid import uuid4
    from backend.providers import media
    for key,value in {'MONTHLY_BUDGET_USD':'5','ELEVENLABS_MODEL':'eleven_multilingual_v2',
        'ELEVENLABS_COST_PER_1000_CHARACTERS_USD':'0.20','NOVELSTUDIO_ENABLE_PAID_GENERATION':'true',
        'ELEVENLABS_VOICE_MAP':json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)})}.items():
        monkeypatch.setenv(key,value)
    novel=client.post('/api/novels',json={'title':'Voice override approval'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    path=f"/api/chapters/{chapter['id']}"
    plan=client.post(path+'/analyze').json()
    scene_id=plan['scenes'][0]['timeline_id']
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    response=client.put(f"/api/characters/{character['id']}",json={'voice_id':character['voice_id'],'voice_provider':'elevenlabs','expected_revision':character['revision']})
    assert response.status_code==200,response.text
    estimate=client.get(path+'/estimate',params={'regenerate_image_scene_ids':scene_id}).json()
    assert estimate['paid_required'] and estimate['voice_segment_count']==1
    assert estimate['category_estimates']['voice']['estimated_micros']==estimate['voice_estimated_micros']
    payload={'paid_confirmed':True,'approved_estimate_token':estimate['estimate_token'],'regenerate_image_scene_ids':[scene_id]}
    batch=client.post(f"/api/novels/{novel['id']}/batch-jobs",json={'paid_confirmed':True,'approved_estimate_token':estimate['estimate_token'],'max_cost':'1','chapter_ids':[chapter['id']]})
    assert batch.status_code==403
    assert client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={**payload,'max_cost':'0.000001'}).status_code==400
    queued=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={**payload,'max_cost':'1'})
    assert queued.status_code==202,queued.text
    assert client.post(f"/api/jobs/{queued.json()['id']}/cancel").status_code==200


def test_character_can_persist_a_distinct_licensed_elevenlabs_voice(client,monkeypatch):
    import json
    from uuid import uuid4
    from backend.database.db import Session
    from backend.models import Job
    from backend.providers import media
    for key,value in {'VOICE_PROVIDER':'elevenlabs','MONTHLY_BUDGET_USD':'5','ELEVENLABS_MODEL':'eleven_multilingual_v2',
        'ELEVENLABS_COST_PER_1000_CHARACTERS_USD':'0.20',
        'ELEVENLABS_VOICE_MAP':json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)})}.items():monkeypatch.setenv(key,value)
    novel=client.post('/api/novels',json={'title':'Distinct voice'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    path=f"/api/chapters/{chapter['id']}";assert client.post(path+'/analyze').status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    update=client.put(f"/api/characters/{character['id']}",json={'voice_id':'elevenlabs:licensed_123','expected_revision':character['revision']})
    assert update.status_code==200,update.text
    assert client.get(path+'/estimate').json()['voice_estimated_micros']>0
    assert client.get(f"/api/characters/{character['id']}/paid-voice-preview/estimate").status_code==200
    monkeypatch.setenv('VOICE_PROVIDER','system')
    invalid=client.post(path+'/jobs',json={})
    assert invalid.status_code==400 and 'ElevenLabs voice ID' in invalid.text
    assert client.put(f"/api/characters/{character['id']}",json={'voice_id':'elevenlabs:bad/route'}).status_code==400
    assert client.put(f"/api/characters/{character['id']}",json={'voice_id':'elevenlabs:licensed_123','voice_provider':'system'}).status_code==400
    monkeypatch.setenv('VOICE_PROVIDER','elevenlabs');monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true')
    quote=client.get(path+'/estimate').json()
    queued=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':quote['estimate_token']})
    assert queued.status_code==202,queued.text
    with Session() as db: assert json.loads(db.get(Job,queued.json()['id']).voices_snapshot)['Mira']=='elevenlabs:licensed_123'
    assert client.post(f"/api/jobs/{queued.json()['id']}/cancel").status_code==200


def test_elevenlabs_direct_voice_id_is_used_as_provider_voice(monkeypatch,tmp_path):
    from backend.providers import elevenlabs_voice as module
    original=httpx.Client;requests=[]
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('ELEVENLABS_API_KEY','fixture')
    def handler(request):
        requests.append(request)
        return httpx.Response(200,headers={'content-type':'audio/pcm'},content=b'\x00\x00'*240)
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    provider=ElevenLabsVoiceProvider('eleven_multilingual_v2',{'en-us':'shared'},lambda:True)
    provider.synthesize('Hello','elevenlabs:licensed_123',tmp_path/'voice.wav','neutral',1,lambda:None)
    assert requests[0].url.path=='/v1/text-to-speech/licensed_123'
