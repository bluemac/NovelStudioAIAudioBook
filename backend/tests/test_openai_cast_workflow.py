"""Chapter-to-approved-episode workflow; all provider activity is disabled."""
import json
from uuid import uuid4
from backend.database.db import Session
from backend.models import Job
from backend.providers.openai_realtime_speech import DEFAULT_VOICE_MAP, resolve_voice_id


def test_openai_cast_keeps_nine_distinct_voices_across_chapters(client,monkeypatch):
    for key,value in {'VOICE_PROVIDER':'openai_realtime','OPENAI_API_KEY':'fixture',
        'OPENAI_REALTIME_MAX_COST_USD':'0.01','MONTHLY_BUDGET_USD':'5',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true'}.items():monkeypatch.setenv(key,value)
    names=['Aria','Bram','Cora','Dara','Elia','Fenn','Galen','Hana','Iris']
    novel=client.post('/api/novels',json={'title':'Nine voices'}).json()
    source='\n\n'.join(f'“Hello,” {name} said.' for name in names)
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'Assembly','number':1,'text':source}).json()
    path=f"/api/chapters/{chapter['id']}"
    analyzed=client.post(path+'/analyze');assert analyzed.status_code==200,analyzed.text
    characters=client.get(f"/api/novels/{novel['id']}/characters").json()
    assigned={c['name']:c['voice_id'] for c in characters}
    assert set(assigned)==set(names)
    resolved={resolve_voice_id(value,DEFAULT_VOICE_MAP) for value in assigned.values()}
    assert len(resolved)==9 and 'alloy' not in resolved and any(value.startswith('openai:') for value in assigned.values())
    later=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'Return','number':2,'text':'“Again,” Aria said. “Yes,” Iris said.'}).json()
    assert client.post(f"/api/chapters/{later['id']}/analyze").status_code==200
    assert {c['name']:c['voice_id'] for c in client.get(f"/api/novels/{novel['id']}/characters").json()}==assigned
    estimate=client.get(path+'/estimate');assert estimate.status_code==200,estimate.text
    assert estimate.json()['paid_required']
    payload={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':estimate.json()['estimate_token']}
    queued=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json=payload)
    assert queued.status_code==202,queued.text
    with Session() as db: assert json.loads(db.get(Job,queued.json()['id']).voices_snapshot)==assigned
    assert client.post(f"/api/jobs/{queued.json()['id']}/cancel").status_code==200
    extra=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'Tenth','number':3,'text':'“Here,” Jora said.'}).json()
    assert client.post(f"/api/chapters/{extra['id']}/analyze").status_code==200
    all_people=client.get(f"/api/novels/{novel['id']}/characters").json()
    jora=next(person for person in all_people if person['name']=='Jora')
    assert jora['effective_voice_identity'] and jora['matches_narrator_voice'] is False
    assert any(other['id']!=jora['id'] and other['effective_voice_identity']==jora['effective_voice_identity'] for other in all_people)


def test_openai_assignment_avoids_duplicate_configured_slots(client,monkeypatch):
    mapping={**DEFAULT_VOICE_MAP,'en-sc':DEFAULT_VOICE_MAP['en-us']}
    monkeypatch.setenv('VOICE_PROVIDER','openai_realtime')
    monkeypatch.setenv('OPENAI_REALTIME_MAX_COST_USD','0.01')
    monkeypatch.setenv('OPENAI_REALTIME_VOICE_MAP',json.dumps(mapping))
    novel=client.post('/api/novels',json={'title':'Custom voice map'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Come,” Aria said. “Go,” Bram said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    people=client.get(f"/api/novels/{novel['id']}/characters").json()
    actual=[resolve_voice_id(person['voice_id'],mapping) for person in people]
    assert len(set(actual))==2 and mapping['en-us'] not in actual
    assert all(person['voice_id']!='en-sc' for person in people)


def test_multi_character_episode_worker_uses_saved_voices_without_rendering(client,monkeypatch,tmp_path):
    import io
    from pathlib import Path
    from PIL import Image
    from sqlalchemy import select
    from backend.jobs import worker
    from backend.models import ProviderAttempt
    from backend.providers.openai_realtime_speech import OpenAIRealtimeSpeech
    for key,value in {'VOICE_PROVIDER':'openai_realtime','OPENAI_API_KEY':'fixture',
        'OPENAI_REALTIME_MAX_COST_USD':'0.01','MONTHLY_BUDGET_USD':'5',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true'}.items():monkeypatch.setenv(key,value)
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    calls=[]
    def speech(self,text,voice,output,check,*,authorize,**kwargs):
        assert authorize();calls.append((text,voice));output.write_bytes(b'RIFF-synthetic')
    monkeypatch.setattr(OpenAIRealtimeSpeech,'synthesize',speech)
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'synthetic output'))
    monkeypatch.setattr(worker,'duration',lambda path:10.0 if Path(path).name.startswith('scene-') else 1.0)
    monkeypatch.setattr(worker,'ensure_audio_cache_integrity',lambda *args:None)
    image=io.BytesIO();Image.new('RGB',(64,64),'blue').save(image,format='PNG')
    class ImageProvider:
        def generate(self,prompt,output,check_cancel):output.write_bytes(image.getvalue())
    monkeypatch.setattr(worker,'image_provider',lambda settings:ImageProvider())
    novel=client.post('/api/novels',json={'title':'Complete cast workflow'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Go,” Aria said. “Stay,” Bram replied.'}).json()
    path=f"/api/chapters/{chapter['id']}";assert client.post(path+'/analyze').status_code==200
    assigned={c['name']:c['voice_id'] for c in client.get(f"/api/novels/{novel['id']}/characters").json()}
    estimate=client.get(path+'/estimate').json()
    queued=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':estimate['estimate_token']})
    assert queued.status_code==202,queued.text
    job_id=queued.json()['id'];assert worker.claim()==job_id;worker.execute(job_id)
    result=client.get(f'/api/jobs/{job_id}').json();assert result['status']=='completed',result['error']
    spoken=dict(calls)
    assert spoken['Go,']==resolve_voice_id(assigned['Aria'],DEFAULT_VOICE_MAP)
    assert spoken['Stay,']==resolve_voice_id(assigned['Bram'],DEFAULT_VOICE_MAP)
    assert spoken['Go,']!=spoken['Stay,']
    timeline=json.loads((tmp_path/'episodes'/str(job_id)/'timeline.json').read_text())
    dialogue=[item for scene in timeline['scenes'] for item in scene['speech'] if item['kind']=='dialogue']
    assert [item['speaker'] for item in dialogue]==['Aria','Bram']
    assert all(item['start'] < item['end'] for item in dialogue)
    assert dialogue[0]['end'] <= dialogue[1]['start']
    with Session() as db:
        attempts=list(db.scalars(select(ProviderAttempt).where(ProviderAttempt.job_id==job_id,ProviderAttempt.category=='voice')))
        assert len(attempts)==len(calls) and all(item.status=='response_received' for item in attempts)


def test_analysis_remains_available_when_openai_pricing_is_unconfigured(client,monkeypatch):
    monkeypatch.setenv('VOICE_PROVIDER','openai_realtime')
    monkeypatch.delenv('OPENAI_REALTIME_MAX_COST_USD',raising=False)
    novel=client.post('/api/novels',json={'title':'Unconfigured speech'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Go,” Aria said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    people=client.get(f"/api/novels/{novel['id']}/characters")
    assert people.status_code==200 and people.json()[0]['effective_voice_identity'] is None
    assert client.get(f"/api/chapters/{chapter['id']}/estimate").status_code==400
