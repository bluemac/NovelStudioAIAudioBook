"""Synthetic speech transport tests; no live provider or FFmpeg execution."""
import io
import json
import wave
from pathlib import Path
import httpx
import pytest

from backend.providers.runpod_voice import RunpodVoiceProvider,safe_audio_url


def fake_convert(source:Path,destination:Path,check_cancel):
    data=io.BytesIO()
    with wave.open(data,'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(24000);wav.writeframes(b'\0\0'*240)
    destination.write_bytes(data.getvalue())


def test_runpod_voice_submits_approved_unchanged_text_and_supported_emotion(monkeypatch,tmp_path):
    from backend.providers import runpod_voice as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    monkeypatch.setattr(module,'convert_mp3_to_wav',fake_convert)
    original=httpx.Client;calls=[];submissions=[];receipts=[]
    def handler(request):
        calls.append(request)
        if request.url.path.endswith('/run'):
            payload=json.loads(request.content)['input']
            assert payload['prompt']=='Leave now.' and payload['voice_id']=='Wise_Woman' and payload['emotion']=='angry'
            return httpx.Response(200,json={'id':'remote-1'})
        if '/status/' in request.url.path:
            return httpx.Response(200,json={'status':'COMPLETED','output':{'result':'https://audio.runpod.ai/file.mp3?sig=private','cost':0.001}})
        assert request.url.host=='audio.runpod.ai' and 'authorization' not in request.headers
        return httpx.Response(200,content=b'synthetic mp3')
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    output=tmp_path/'voice.wav';RunpodVoiceProvider({'en-us':'Wise_Woman'}).synthesize('Leave now.','en-us',output,'anger',1,lambda:None,
        authorize=lambda:True,on_submitted=submissions.append,on_response=receipts.append)
    assert output.read_bytes().startswith(b'RIFF') and submissions==['remote-1'] and receipts==[{'cost':0.001}]
    assert len(calls)==3


def test_runpod_voice_denial_and_uncertain_post_never_retry(monkeypatch,tmp_path):
    from backend.providers import runpod_voice as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    original=httpx.Client;calls=[]
    def handler(request):calls.append(request);raise httpx.ReadTimeout('fixture',request=request)
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    provider=RunpodVoiceProvider({'en-us':'Wise_Woman'})
    with pytest.raises(RuntimeError,match='not authorized'):
        provider.synthesize('Hello','en-us',tmp_path/'voice.wav','whispering',1,lambda:None,authorize=lambda:False,on_submitted=lambda _:None,on_response=lambda _:None)
    assert not calls
    with pytest.raises(httpx.ReadTimeout):
        provider.synthesize('Hello','en-us',tmp_path/'voice.wav','whispering',1,lambda:None,authorize=lambda:True,on_submitted=lambda _:None,on_response=lambda _:None)
    assert len(calls)==1
    assert not safe_audio_url('http://127.0.0.1/private') and not safe_audio_url('https://audio.runpod.ai.evil.test/file')


def test_runpod_voice_resumes_known_remote_id_without_submission(monkeypatch,tmp_path):
    from backend.providers import runpod_voice as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    original=httpx.Client;calls=[];receipts=[]
    def handler(request):
        calls.append(request);assert request.method=='GET' and '/status/' in request.url.path
        return httpx.Response(200,json={'status':'COMPLETED','output':{'result':'http://127.0.0.1/secret','cost':0.2}})
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    with pytest.raises(RuntimeError,match='unsupported audio location'):
        RunpodVoiceProvider({'en-us':'Wise_Woman'}).synthesize('Hello','en-us',tmp_path/'voice.wav','neutral',1,lambda:None,remote_id='remote-1',on_response=receipts.append)
    assert len(calls)==1 and receipts==[{'cost':0.2}]


def test_runpod_voice_quote_is_configurable_and_binds_mixed_providers(monkeypatch):
    import json
    from backend.agents.director.director import analyze
    from backend.providers import media
    from backend.providers.voice import configured_voice_settings,VoiceSettings
    from backend.services.costing.voice import paid_voice_quote
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    monkeypatch.setenv('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD','0.10')
    monkeypatch.setenv('RUNPOD_VOICE_MAP',json.dumps({name:f'voice_{i}' for i,name in enumerate(media.VOICES)}))
    monkeypatch.setenv('RUNPOD_API_KEY','private-fixture')
    paid=configured_voice_settings('runpod_voice');assert 'private-fixture' not in paid.model_dump_json()
    plan=analyze(1,'“Hello,” Mira said.','fantasy')
    quote=paid_voice_quote(plan,{'Mira':'runpod:Voice_123'},{'Mira':1.0},VoiceSettings(),{'Mira':paid})
    assert len(quote['segments'])==1 and quote['estimated_micros']>0
    with pytest.raises(ValueError):paid_voice_quote(plan,{'Mira':'runpod:bad/id'},{},VoiceSettings(),{'Mira':paid})
