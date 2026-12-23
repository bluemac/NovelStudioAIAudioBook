"""Provider selection and job snapshots are exercised without media or network."""
import json
from pathlib import Path

from backend.database.db import Session
from backend.jobs import worker
from backend.models import Character, Job


def test_character_voice_provider_is_snapshotted_and_used_offline(client, monkeypatch, tmp_path):
    monkeypatch.setenv('VOICE_PROVIDER','system')
    monkeypatch.setenv('VOICE_LOCAL_URL','http://localhost:9911')
    monkeypatch.setenv('VOICE_LOCAL_MODEL_REVISION','fixture-model')
    novel=client.post('/api/novels',json={'title':'Character voice providers'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'The sky darkened.\n\n“Hello,” Mira said.'}).json()
    analysis=client.post(f"/api/chapters/{chapter['id']}/analyze")
    assert analysis.status_code==200
    plan=analysis.json()
    for scene in plan['scenes']:
        for segment in scene['segments']:
            segment['text']='Echo';segment['emotion']='neutral'
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    person=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    person['voice_id']='en-us'  # Match the narrator so provider choice is the only cache distinction.
    url=f"/api/characters/{person['id']}"
    assert client.put(url,json={'voice_id':person['voice_id'],'description':'','voice_provider':'paid'}).status_code==422
    assert client.put(url,json={'voice_id':person['voice_id'],'description':'','voice_provider':'local_http'}).json()['voice_provider']=='local_http'
    created=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'})
    assert created.status_code==202,created.text
    assert 'voice_overrides_snapshot' not in created.json()
    job_id=created.json()['id']
    with Session() as db:
        snapshot=json.loads(db.get(Job,job_id).voice_overrides_snapshot)
        assert snapshot[person['name']]['provider']=='local_http'
        assert snapshot[person['name']]['model_revision']=='fixture-model'
    # Later changes cannot alter a queued episode's provider choice.
    assert client.put(url,json={'voice_id':person['voice_id'],'description':'','voice_provider':'system'}).status_code==200
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'duration',lambda path:10.0 if Path(path).name.startswith('scene-') else 1.0)
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'fake media'))
    providers=[]
    class Voice:
        def __init__(self,settings): self.settings=settings
        def synthesize(self,text,voice,output,emotion,speed,check):
            providers.append(self.settings.provider);output.write_bytes(b'fake audio')
    class Image:
        def generate(self,prompt,output,check,**kwargs): output.write_bytes(b'fake image')
    monkeypatch.setattr(worker,'voice_provider',lambda settings:Voice(settings))
    monkeypatch.setattr(worker,'image_provider',lambda settings:Image())
    assert worker.claim()==job_id
    worker.execute(job_id)
    state=client.get(f'/api/jobs/{job_id}').json()
    assert state['status']=='completed',state['error']
    assert 'local_http' in providers and 'system' in providers
    timeline=json.loads((tmp_path/'episodes'/str(job_id)/'timeline.json').read_text())
    speech=[item for scene in timeline['scenes'] for item in scene['speech'] if item['speaker']==person['name']]
    assert speech and all(item['voice_provider']=='local_http' for item in speech)
    assert 'localhost:9911' not in json.dumps(timeline)
    # Ordinary edits from older clients preserve the selected provider.
    assert client.put(url,json={'voice_id':person['voice_id'],'description':'Changed'}).json()['voice_provider']=='system'
    assert client.put(url,json={'voice_id':person['voice_id'],'description':'Changed','voice_provider':None}).json()['voice_provider'] is None


def test_voice_preview_uses_character_override_without_network(client, monkeypatch, tmp_path):
    from backend.api import main
    monkeypatch.setenv('VOICE_PROVIDER','system')
    monkeypatch.setenv('VOICE_LOCAL_URL','http://localhost:9911')
    monkeypatch.setenv('VOICE_LOCAL_MODEL_REVISION','preview-fixture')
    monkeypatch.setattr(main,'ROOT',tmp_path)
    seen=[]
    class Voice:
        def synthesize(self,text,voice,output,emotion,speed,check): output.write_bytes(b'fake audio')
    def provider(settings): seen.append(settings.provider);return Voice()
    monkeypatch.setattr(main,'voice_provider',provider)
    novel=client.post('/api/novels',json={'title':'Character preview'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    person=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    assert client.put(f"/api/characters/{person['id']}",json={'voice_id':person['voice_id'],'description':'','voice_provider':'local_http'}).status_code==200
    response=client.get(f"/api/characters/{person['id']}/voice-preview")
    assert response.status_code==200 and seen==['local_http']


def test_unconfigured_character_provider_rejects_job_without_disclosing_settings(client, monkeypatch):
    from backend.api import main
    original=main.configured_voice_settings
    def configured(provider=None, local_config=None):
        if provider=='local_http': raise ValueError('private provider detail')
        return original(provider,local_config)
    monkeypatch.setattr(main,'configured_voice_settings',configured)
    monkeypatch.setenv('VOICE_PROVIDER','system')
    novel=client.post('/api/novels',json={'title':'Invalid character provider'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    person=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    assert client.put(f"/api/characters/{person['id']}",json={'voice_id':person['voice_id'],'description':'','voice_provider':'local_http'}).status_code==200
    response=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'})
    assert response.status_code==400
    assert 'speaking character' in response.text and 'private provider detail' not in response.text
    assert client.get(f"/api/chapters/{chapter['id']}/jobs").json()==[]


def test_unused_character_override_does_not_block_job(client, monkeypatch):
    from backend.api import main
    original=main.configured_voice_settings
    def configured(provider=None, local_config=None):
        if provider=='piper': raise AssertionError('unused provider should not be configured')
        return original(provider,local_config)
    monkeypatch.setattr(main,'configured_voice_settings',configured)
    monkeypatch.setenv('VOICE_PROVIDER','system')
    novel=client.post('/api/novels',json={'title':'Unused character provider'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A star fell.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    with Session() as db:
        db.add(Character(novel_id=novel['id'],name='Absent',description='',voice_id='en-us',voice_provider='piper'))
        db.commit()
    response=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'})
    assert response.status_code==202,response.text
    assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code==200


def test_shared_provider_configuration_is_snapshotted_once_per_job(client, monkeypatch):
    from backend.api import main
    monkeypatch.setenv('VOICE_PROVIDER','system')
    monkeypatch.setenv('VOICE_LOCAL_URL','http://localhost:9911')
    monkeypatch.setenv('VOICE_LOCAL_MODEL_REVISION','shared-fixture')
    novel=client.post('/api/novels',json={'title':'Shared voice provider'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Hello,” Mira said.\n\n“Go,” Rowan said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    people=client.get(f"/api/novels/{novel['id']}/characters").json()
    assert {person['name'] for person in people} >= {'Mira','Rowan'}
    for person in people:
        assert client.put(f"/api/characters/{person['id']}",json={'voice_id':person['voice_id'],'description':'','voice_provider':'local_http'}).status_code==200
    calls=[];original=main.configured_voice_settings
    def configured(provider=None, local_config=None):
        calls.append(provider)
        return original(provider,local_config)
    monkeypatch.setattr(main,'configured_voice_settings',configured)
    response=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'})
    assert response.status_code==202,response.text
    assert calls.count('local_http')==1
    with Session() as db:
        overrides=json.loads(db.get(Job,response.json()['id']).voice_overrides_snapshot)
        assert {'Mira','Rowan'} <= set(overrides)
    assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code==200


def test_uncertain_local_voice_preview_requires_explicit_reset(client,monkeypatch,tmp_path):
    from backend.api import main
    monkeypatch.setenv('VOICE_LOCAL_URL','http://localhost:9911')
    monkeypatch.setenv('VOICE_LOCAL_MODEL_REVISION','preview-uncertain')
    monkeypatch.setattr(main,'ROOT',tmp_path)
    calls=[]
    class Voice:
        def synthesize(self,text,voice,output,emotion,speed,check):
            calls.append(text)
            if len(calls)==1: raise TimeoutError('response lost after submission')
            output.write_bytes(b'simulated audio')
    monkeypatch.setattr(main,'voice_provider',lambda settings:Voice())
    novel=client.post('/api/novels',json={'title':'Uncertain preview'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Hello,” Mira said.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    person=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    assert client.put(f"/api/characters/{person['id']}",json={'voice_id':person['voice_id'],'description':'','voice_provider':'local_http'}).status_code==200
    url=f"/api/characters/{person['id']}/voice-preview"
    assert client.get(url).status_code==503
    second=client.get(url)
    assert second.status_code==409 and 'may still have run' in second.text and len(calls)==1
    assert client.delete(url).status_code==204
    assert client.get(url).status_code==200 and len(calls)==2
    assert not list((tmp_path/'cache').glob('*.preview.pending'))
    preview=next((tmp_path/'cache').glob('*.wav'))
    preview.with_suffix('.preview.pending').write_text('pending')
    assert client.get(url).status_code==200 and len(calls)==2
    assert not list((tmp_path/'cache').glob('*.preview.pending'))


def test_uncertain_local_voice_segment_is_not_resubmitted_on_retry(client,monkeypatch,tmp_path):
    monkeypatch.setenv('VOICE_PROVIDER','local_http')
    monkeypatch.setenv('VOICE_LOCAL_URL','http://localhost:9911')
    monkeypatch.setenv('VOICE_LOCAL_MODEL_REVISION','segment-uncertain')
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    calls=[]
    class Voice:
        def synthesize(self,text,voice,output,emotion,speed,check):
            calls.append(text);raise TimeoutError('response lost after submission')
    monkeypatch.setattr(worker,'voice_provider',lambda settings:Voice())
    novel=client.post('/api/novels',json={'title':'Uncertain voice segment'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon woke.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
    assert worker.claim()==job['id'];worker.execute(job['id'])
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='failed'
    assert len(list((tmp_path/'cache').glob('*.voice.pending')))==1
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code==200
    assert worker.claim()==job['id'];worker.execute(job['id'])
    result=client.get(f"/api/jobs/{job['id']}").json()
    assert result['status']=='failed' and 'may still have run' in result['error']
    assert len(calls)==1


def test_completed_local_voice_is_reused_after_later_render_failure(client,monkeypatch,tmp_path):
    monkeypatch.setenv('VOICE_PROVIDER','local_http')
    monkeypatch.setenv('VOICE_LOCAL_URL','http://localhost:9911')
    monkeypatch.setenv('VOICE_LOCAL_MODEL_REVISION','segment-cache')
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    calls=[];render_calls=[]
    class Voice:
        def synthesize(self,text,voice,output,emotion,speed,check):calls.append(text);output.write_bytes(b'simulated audio')
    class Image:
        def generate(self,prompt,output,check,**kwargs):output.write_bytes(b'simulated image')
    monkeypatch.setattr(worker,'voice_provider',lambda settings:Voice())
    monkeypatch.setattr(worker,'image_provider',lambda settings:Image())
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    def render(args):
        if not render_calls:render_calls.append(1);raise RuntimeError('simulated render interruption')
        Path(args[-1]).write_bytes(b'simulated media')
    monkeypatch.setattr(worker,'run',render)
    novel=client.post('/api/novels',json={'title':'Cached local voice'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon woke.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
    assert worker.claim()==job['id'];worker.execute(job['id'])
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='failed'
    assert len(calls)==1 and not list((tmp_path/'cache').glob('*.voice.pending'))
    cached=next((tmp_path/'cache').glob('*.wav'))
    cached.with_suffix('.voice.pending').write_text('pending')
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code==200
    assert worker.claim()==job['id'];worker.execute(job['id'])
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='completed'
    assert len(calls)==1
    assert not list((tmp_path/'cache').glob('*.voice.pending'))


def test_cancellation_before_local_voice_slot_keeps_segment_retryable(client,monkeypatch,tmp_path):
    from contextlib import contextmanager
    monkeypatch.setenv('VOICE_PROVIDER','local_http')
    monkeypatch.setenv('VOICE_LOCAL_URL','http://localhost:9911')
    monkeypatch.setenv('VOICE_LOCAL_MODEL_REVISION','before-voice-slot')
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    original_slot=worker.provider_slot
    @contextmanager
    def interrupted(kind,check):
        if kind=='voice':raise InterruptedError('Cancelled by user')
        with original_slot(kind,check):yield
    monkeypatch.setattr(worker,'provider_slot',interrupted)
    novel=client.post('/api/novels',json={'title':'Cancel before voice slot'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon woke.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
    assert worker.claim()==job['id'];worker.execute(job['id'])
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='cancelled'
    assert not list((tmp_path/'cache').glob('*.voice.pending'))
    monkeypatch.setattr(worker,'provider_slot',original_slot)
    class Voice:
        def synthesize(self,text,voice,output,emotion,speed,check):output.write_bytes(b'simulated speech')
    class Image:
        def generate(self,prompt,output,check,**kwargs):output.write_bytes(b'simulated image')
    monkeypatch.setattr(worker,'voice_provider',lambda settings:Voice())
    monkeypatch.setattr(worker,'image_provider',lambda settings:Image())
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'simulated media'))
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code==200
    assert worker.claim()==job['id'];worker.execute(job['id'])
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='completed'
