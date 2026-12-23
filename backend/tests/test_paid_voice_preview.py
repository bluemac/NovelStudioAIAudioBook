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
