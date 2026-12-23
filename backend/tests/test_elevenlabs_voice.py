"""Synthetic contract tests; no real provider or media rendering is invoked."""
import wave

import httpx
import pytest

from backend.providers.elevenlabs_voice import ElevenLabsVoiceProvider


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


def test_configured_paid_voice_remains_blocked_until_job_and_preview_accounting_are_connected(client, monkeypatch):
    import json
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
    assert client.get('/api/providers/status').json()['voice']['status']=='disabled'
    novel=client.post('/api/novels',json={'title':'Blocked paid voice'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    assert client.get(f"/api/characters/{character['id']}/voice-preview").status_code==403
    assert client.post(f"/api/chapters/{chapter['id']}/jobs",json={}).status_code==403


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
