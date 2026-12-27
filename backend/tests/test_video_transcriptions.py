"""Offline video transcription tests; no real media or model execution."""
from pathlib import Path
from sqlalchemy import select


def test_uploaded_video_is_transcribed_and_can_be_used_as_a_chapter(client,monkeypatch):
    from backend.database.db import ROOT,Session
    from backend.models import VideoTranscription
    from backend.services import transcription
    novel=client.post('/api/novels',json={'title':'Transcript project'}).json()
    url=f"/api/novels/{novel['id']}/video-transcriptions"
    video={'file':('episode.mp4',b'\0\0\0\x18ftypisomsynthetic','video/mp4')}
    assert client.post(url,data={'authorized':'false'},files=video).status_code==400
    response=client.post(url,data={'authorized':'true'},files=video)
    assert response.status_code==202,response.text
    job=response.json();assert job['status']=='queued' and 'transcript' not in job
    with Session() as db: source=ROOT/db.get(VideoTranscription,job['id']).source_path
    assert source.is_file()
    def fake_transcription(source,output,**kwargs):
        kwargs['timings'].append({'start':0.5,'end':3.5,'text':'Hello from the scene.'})
        return 'Hello from the scene.\nThe gate opens.'
    monkeypatch.setattr(transcription,'audio_to_text',fake_transcription)
    assert transcription.claim_transcription()==job['id'];transcription.execute_transcription(job['id'])
    detail=client.get(f"/api/video-transcriptions/{job['id']}").json()
    assert detail['status']=='completed' and detail['transcript']=='Hello from the scene.\nThe gate opens.' and detail['has_timings'] is True
    assert not source.exists()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'Episode','text':detail['transcript']})
    assert chapter.status_code==201 and chapter.json()['text']==detail['transcript']
    assert client.post(f"/api/chapters/{chapter.json()['id']}/analyze").status_code==200


def test_failed_transcription_keeps_source_and_retries(client,monkeypatch):
    from backend.database.db import ROOT,Session
    from backend.models import VideoTranscription
    from backend.services import transcription
    novel=client.post('/api/novels',json={'title':'Transcription retry'}).json()
    response=client.post(f"/api/novels/{novel['id']}/video-transcriptions",data={'authorized':'true'},files={'file':('episode.mp4',b'\0\0\0\x18ftypisomtest','video/mp4')})
    job=response.json();assert transcription.claim_transcription()==job['id']
    def fail(*args,**kwargs):raise RuntimeError('private path')
    monkeypatch.setattr(transcription,'audio_to_text',fail);transcription.execute_transcription(job['id'])
    status=client.get(f"/api/video-transcriptions/{job['id']}").json()
    assert status['status']=='failed' and 'private path' not in status['error']
    with Session() as db: assert (ROOT/db.get(VideoTranscription,job['id']).source_path).is_file()
    assert client.post(f"/api/video-transcriptions/{job['id']}/retry").json()['status']=='queued'
    monkeypatch.setattr(transcription,'audio_to_text',lambda *_,**kwargs:'Recovered text.')
    assert transcription.claim_transcription()==job['id'];transcription.execute_transcription(job['id'])
    assert client.get(f"/api/video-transcriptions/{job['id']}").json()['transcript']=='Recovered text.'


def test_audio_extraction_and_model_contract_are_offline(monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace
    from backend.services import transcription
    calls={}
    def run(args, **kwargs): calls['command']=args
    class Model:
        def __init__(self, name, **kwargs): calls['model']=(name,kwargs)
        def transcribe(self, path, **kwargs):
            calls['transcribe']=(path,kwargs)
            return iter([SimpleNamespace(text=' First line ',start=0.1,end=1.2),SimpleNamespace(text=' Second line ',start=1.3,end=2.4)]),None
    monkeypatch.setattr(transcription,'ffmpeg_binary',lambda:'ffmpeg')
    monkeypatch.setattr(transcription.subprocess,'run',run)
    monkeypatch.setitem(sys.modules,'faster_whisper',SimpleNamespace(WhisperModel=Model))
    monkeypatch.setenv('NOVELSTUDIO_TRANSCRIPTION_MODEL','base')
    timings=[]
    assert transcription.audio_to_text(tmp_path/'source.mp4',tmp_path/'audio.wav',timings=timings)=='First line\nSecond line'
    assert timings==[{'start':0.1,'end':1.2,'text':'First line'},{'start':1.3,'end':2.4,'text':'Second line'}]
    assert calls['command'][calls['command'].index('-map')+1]=='0:a:0'
    assert calls['model'][0]=='base' and calls['model'][1]['device']=='cpu'
    assert calls['transcribe'][1]['vad_filter'] is True


def test_failed_transcription_can_be_removed(client, monkeypatch):
    from backend.database.db import ROOT,Session
    from backend.models import VideoTranscription
    from backend.services import transcription
    novel=client.post('/api/novels',json={'title':'Removal'}).json()
    job=client.post(f"/api/novels/{novel['id']}/video-transcriptions",data={'authorized':'true'},files={'file':('episode.mp4',b'\0\0\0\x18ftypisomtest','video/mp4')}).json()
    assert client.delete(f"/api/video-transcriptions/{job['id']}").status_code==409
    assert transcription.claim_transcription()==job['id']
    monkeypatch.setattr(transcription,'audio_to_text',lambda *_,**kwargs: (_ for _ in ()).throw(ValueError('No speech detected')))
    transcription.execute_transcription(job['id'])
    with Session() as db: source=ROOT/db.get(VideoTranscription,job['id']).source_path
    assert client.delete(f"/api/video-transcriptions/{job['id']}").status_code==204
    assert not source.exists()
