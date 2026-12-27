"""Voice clip extraction contracts without processing media or paid calls."""
from pathlib import Path
from backend.api import video_voice_samples


def test_extraction_requires_authorization_and_returns_selected_clip(client, monkeypatch):
    novel=client.post('/api/novels',json={'title':'Voice sample project'}).json()['id']
    character=client.post(f'/api/novels/{novel}/characters',json={'name':'Ari'}).json()['id']
    url=f'/api/characters/{character}/video-voice-sample'
    video={'file':('video.mp4',b'\0\0\0\x18ftypisomsynthetic','video/mp4')}
    def extract(source,output,container,start,duration):
        assert source.exists() and container=='mov' and start==3 and duration==12
        return b'RIFF'+b'\0'*4+b'WAVE'+b'\0'*50
    monkeypatch.setattr(video_voice_samples,'extract_clip',extract)
    assert client.post(url,data={'authorized':'false','start':'3','end':'15'},files=video).status_code==400
    assert client.post(url,data={'authorized':'true','start':'0','end':'61'},files=video).status_code==400
    assert client.post(url,data={'authorized':'true','start':'nan','end':'15'},files=video).status_code==400
    response=client.post(url,data={'authorized':'true','start':'3','end':'15'},files=video)
    assert response.status_code==200 and response.headers['content-type']=='audio/wav' and response.content.startswith(b'RIFF')
    assert client.post('/api/characters/999999/video-voice-sample',data={'authorized':'true','start':'3','end':'15'},files=video).status_code==404


def test_ffmpeg_receives_audio_only_and_bounded_duration(monkeypatch,tmp_path):
    calls=[]
    monkeypatch.setattr(video_voice_samples,'ffmpeg_binary',lambda:'ffmpeg')
    def run(args,**kwargs):
        calls.append(args);Path(args[-1]).write_bytes(b'RIFF'+b'\0'*4+b'WAVE'+b'\0'*50)
    monkeypatch.setattr(video_voice_samples.subprocess,'run',run)
    assert video_voice_samples.extract_clip(tmp_path/'input',tmp_path/'out.wav','mov',3.5,12).startswith(b'RIFF')
    command=calls[0]
    assert command[command.index('-map')+1]=='0:a:0'
    assert command[command.index('-ss')+1]=='3.5' and command[command.index('-t')+1]=='12'
    assert '-vn' in command and command[command.index('-protocol_whitelist')+1]=='file,pipe'


def test_auto_voice_selection_uses_local_match_and_guards_revision(client,monkeypatch):
    from backend.services import voice_matching
    novel=client.post('/api/novels',json={'title':'Automatic voice'}).json()['id']
    a=client.post(f'/api/novels/{novel}/characters',json={'name':'Ari'}).json()
    b=client.post(f'/api/novels/{novel}/characters',json={'name':'Bea'}).json()
    seen=[]
    def choose(path,used):
        seen.append(used);assert path.exists();return 'en-uk-rp'
    monkeypatch.setattr(voice_matching,'choose_system_voice',choose)
    url=f"/api/characters/{a['id']}/auto-select-system-voice"
    file={'file':('sample.wav',b'RIFF'+b'\0'*4+b'WAVE'+b'\0'*50,'audio/wav')}
    response=client.post(url,data={'expected_revision':a['revision']},files=file)
    assert response.status_code==200 and response.json()['voice_id']=='en-uk-rp'
    assert b['voice_id'] in seen[0]
    saved=client.get(f"/api/characters/{a['id']}").json()
    assert saved['voice_id']=='en-uk-rp' and saved['voice_provider']=='system' and saved['revision']==a['revision']+1
    assert client.post(url,data={'expected_revision':a['revision']},files=file).status_code==409


def test_local_matching_prefers_unused_voices(monkeypatch,tmp_path):
    from backend.services import voice_matching
    def fake_features(path):
        return {'sample.wav':(1.,1.),'en-sc.wav':(1.,1.),'en-westindies.wav':(1.1,1.),'en-uk-north.wav':(2.,2.),'en-uk-rp.wav':(2.,2.),'en.wav':(2.,2.)}[path.name]
    monkeypatch.setattr(voice_matching,'features',fake_features)
    monkeypatch.setattr(voice_matching,'local_reference',lambda voice,folder:folder/(voice+'.wav'))
    assert voice_matching.choose_system_voice(tmp_path/'sample.wav',{'en-sc'})=='en-westindies'


def test_acoustic_features_handle_voiced_and_silent_samples(tmp_path):
    import math
    import wave
    import numpy as np
    import pytest
    from backend.services.voice_matching import features
    rate=16000
    def write(name, samples):
        path=tmp_path/name
        with wave.open(str(path),'wb') as wav:
            wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(rate)
            wav.writeframes((samples*32767).astype('<i2').tobytes())
        return path
    samples=.25*np.sin(2*np.pi*145*np.arange(rate*2)/rate)
    pitch,centroid=features(write('voiced.wav',samples))
    assert 100 < math.exp(pitch) < 200 and math.isfinite(centroid)
    with pytest.raises(ValueError,match='clear speech'):
        features(write('silence.wav',np.zeros(rate*2)))
