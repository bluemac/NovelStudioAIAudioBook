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
