"""RunPod speech approval uses synthetic configuration; no provider is called."""
import json
from uuid import uuid4

from backend.database.db import Session
from backend.models import Job
from backend.providers import media


def configure(monkeypatch):
    values={'VOICE_PROVIDER':'runpod_voice','MONTHLY_BUDGET_USD':'5','NOVELSTUDIO_ENABLE_PAID_GENERATION':'true',
        'RUNPOD_API_KEY':'fixture','RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD':'0.10',
        'RUNPOD_VOICE_MAP':json.dumps({name:f'voice_{i}' for i,name in enumerate(media.VOICES)})}
    for key,value in values.items():monkeypatch.setenv(key,value)


def test_runpod_speech_is_approved_snapshotted_and_preview_is_honest(client,monkeypatch):
    configure(monkeypatch)
    novel=client.post('/api/novels',json={'title':'RunPod voice'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    path=f"/api/chapters/{chapter['id']}";assert client.post(path+'/analyze').status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    update=client.put(f"/api/characters/{character['id']}",json={'voice_id':'runpod:Wise_Woman','expected_revision':character['revision']})
    assert update.status_code==200,update.text
    assert client.get(f"/api/characters/{character['id']}/voice-preview").status_code==403
    assert client.get('/api/providers/status').json()['voice']['status']=='configured'
    quote=client.get(path+'/estimate').json();assert quote['paid_required'] and quote['voice_segment_count']==2
    data={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':quote['estimate_token']}
    assert client.post(path+'/jobs',json={}).status_code==400
    assert client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={**data,'approved_estimate_token':'a'*64}).status_code==400
    queued=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json=data)
    assert queued.status_code==202,queued.text
    with Session() as db:
        job=db.get(Job,queued.json()['id']);assert json.loads(job.voices_snapshot)['Mira']=='runpod:Wise_Woman'
        assert json.loads(job.voice_config)['provider']=='runpod_voice' and 'fixture' not in job.voice_config
    assert client.post(f"/api/jobs/{queued.json()['id']}/cancel").status_code==200


def test_runpod_and_elevenlabs_voice_costs_combine(client,monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv('ELEVENLABS_MODEL','eleven_multilingual_v2')
    monkeypatch.setenv('ELEVENLABS_COST_PER_1000_CHARACTERS_USD','0.20')
    monkeypatch.setenv('ELEVENLABS_VOICE_MAP',json.dumps({name:f'eleven_{i}' for i,name in enumerate(media.VOICES)}))
    novel=client.post('/api/novels',json={'title':'Mixed speech'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    path=f"/api/chapters/{chapter['id']}";assert client.post(path+'/analyze').status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    response=client.put(f"/api/characters/{character['id']}",json={'voice_id':'elevenlabs:licensed_123','voice_provider':'elevenlabs','expected_revision':character['revision']})
    assert response.status_code==200,response.text
    quote=client.get(path+'/estimate').json();assert quote['paid_required'] and quote['voice_segment_count']==2
    accepted=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'paid_confirmed':True,'max_cost':'1','approved_estimate_token':quote['estimate_token']})
    assert accepted.status_code==202,accepted.text
    assert client.post(f"/api/jobs/{accepted.json()['id']}/cancel").status_code==200
