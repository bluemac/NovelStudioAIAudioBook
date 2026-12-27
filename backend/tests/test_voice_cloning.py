"""Voice cloning tests use synthetic samples and mocked provider responses only."""
import httpx
import pytest
from uuid import uuid4


def setup_clone(client,monkeypatch):
    for key,value in {'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','ELEVENLABS_API_KEY':'test-only',
                      'ELEVENLABS_CLONE_ESTIMATE_USD':'0.25','MONTHLY_BUDGET_USD':'100'}.items():monkeypatch.setenv(key,value)
    novel=client.post('/api/novels',json={'title':'Clone tests'}).json()
    character=client.post(f"/api/novels/{novel['id']}/characters",json={'name':'Test character'}).json()
    base=f"/api/characters/{character['id']}";estimate=client.get(base+'/voice-clone/estimate').json()
    return character,base,estimate


def payload(estimate,**changes):
    return {'consent':'true','paid_confirmed':'true','estimate_token':estimate['estimate_token'],
            'max_cost_micros':str(estimate['estimate_micros']),'expected_revision':str(estimate['revision']),**changes}


def test_clone_consent_budget_idempotence_and_character_assignment(client,monkeypatch):
    from backend.api import voice_cloning
    character,base,estimate=setup_clone(client,monkeypatch);calls=[]
    usage_before=client.get('/api/usage').json()
    monkeypatch.setattr(voice_cloning,'create_clone',lambda name,samples:(calls.append((name,samples)) or ('voice_123',False)))
    file={'files':('voice.wav',b'RIFF1234WAVEsynthetic','audio/wav')};headers={'Idempotency-Key':str(uuid4())}
    assert client.post(base+'/voice-clone',data=payload(estimate,consent='false'),files=file,headers=headers).status_code==400
    assert client.post(base+'/voice-clone',data=payload(estimate,max_cost_micros='1'),files=file,headers=headers).status_code==400
    assert not calls
    response=client.post(base+'/voice-clone',data=payload(estimate),files=file,headers=headers)
    assert response.status_code==200,response.text
    assert response.json()['status']=='completed' and response.json()['voice_id']=='voice_123'
    saved=client.get(f"/api/characters/{character['id']}").json()
    assert saved['voice_id']=='elevenlabs:voice_123' and saved['voice_provider']=='elevenlabs'
    assert client.post(base+'/voice-clone',data=payload(estimate),files=file,headers=headers).json()['status']=='completed'
    assert len(calls)==1
    usage_after=client.get('/api/usage').json()
    assert usage_after['monthly_estimated_micros']==usage_before['monthly_estimated_micros']+250000
    assert usage_after['monthly_reserved_micros']==usage_before['monthly_reserved_micros']+250000
    assert usage_after['monthly_unknown_charge_count']==usage_before['monthly_unknown_charge_count']+1
    assert any(item['kind']=='voice_clone' and item['id']==headers['Idempotency-Key'] for item in usage_after['standalone_attempts'])
    reviewed=client.post(f"/api/voice-clones/{headers['Idempotency-Key']}/review",data={'acknowledge':'true'})
    assert reviewed.status_code==200 and reviewed.json()['reviewed'] is True


def test_uncertain_clone_never_resubmits_without_review(client,monkeypatch):
    from backend.api import voice_cloning
    character,base,estimate=setup_clone(client,monkeypatch);calls=[]
    def fail(*args):calls.append(1);raise TimeoutError('private detail')
    monkeypatch.setattr(voice_cloning,'create_clone',fail)
    file={'files':('voice.mp3',b'ID3synthetic','audio/mpeg')};token=str(uuid4());headers={'Idempotency-Key':token}
    response=client.post(base+'/voice-clone',data=payload(estimate),files=file,headers=headers)
    assert response.status_code==502 and 'private detail' not in response.text
    assert client.get(f'/api/voice-clones/{token}').json()['status']=='uncertain'
    assert client.post(base+'/voice-clone',data=payload(estimate),files=file,headers=headers).json()['status']=='uncertain'
    assert client.post(base+'/voice-clone',data=payload(estimate),files=file,headers={'Idempotency-Key':str(uuid4())}).status_code==409
    assert len(calls)==1
    assert client.post(f'/api/voice-clones/{token}/review',data={'acknowledge':'true'}).status_code==200


def test_clone_requires_verification_does_not_assign_voice(client,monkeypatch):
    from backend.api import voice_cloning
    character,base,estimate=setup_clone(client,monkeypatch)
    monkeypatch.setattr(voice_cloning,'create_clone',lambda *args:('pending_id',True))
    response=client.post(base+'/voice-clone',data=payload(estimate),files={'files':('x.wav',b'RIFF1234WAVEtest','audio/wav')},headers={'Idempotency-Key':str(uuid4())})
    assert response.json()['status']=='verification_required'
    assert client.get(f"/api/characters/{character['id']}").json()['voice_provider'] is None


def test_clone_transport_uses_documented_multipart_and_no_retry(monkeypatch):
    from backend.providers import voice_clone
    monkeypatch.setenv('ELEVENLABS_API_KEY','test-only');original=httpx.Client;requests=[]
    def handler(request):
        requests.append(request);assert request.url.host=='api.elevenlabs.io'
        assert request.url.path=='/v1/voices/add' and request.headers['xi-api-key']=='test-only'
        assert b'name="files[]"' in request.content
        return httpx.Response(200,json={'voice_id':'voice_123','requires_verification':False})
    monkeypatch.setattr(voice_clone.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    assert voice_clone.create_clone('Test',[('sample.wav',b'RIFF1234WAVEtest','audio/wav')])==('voice_123',False)
    assert len(requests)==1
