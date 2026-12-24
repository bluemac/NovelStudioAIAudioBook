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
    assert client.post(base+'/generate-paid',headers={'Idempotency-Key':key},json=body).json()==response.json()
    assert client.get(f'/api/paid-sound-attempts/{key}').json()==response.json()
    assert client.get(base).json()[0]['source_type']=='elevenlabs'
    assert client.get('/api/usage').json()['monthly_reserved_micros']>=100000
    assert len(calls)==1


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
