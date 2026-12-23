"""Encoding configuration and job snapshots only; no FFmpeg execution."""
import pytest
from backend.services.encoding import video_encoder_args
from backend.database.db import Session
from backend.models import Job


def test_encoder_options_are_separate_and_validated():
    assert video_encoder_args('libx264','fast','720p') == ['-c:v','libx264','-preset','ultrafast','-crf','23']
    hardware = video_encoder_args('h264_videotoolbox','high','1080p')
    assert hardware == ['-c:v','h264_videotoolbox','-b:v','12000k']
    assert '-crf' not in hardware and '-preset' not in hardware
    with pytest.raises(ValueError): video_encoder_args('unknown','fast','720p')
    with pytest.raises(ValueError): video_encoder_args('h264_videotoolbox','fast','unknown')


def test_encoder_selection_is_saved_per_job(client):
    novel=client.post('/api/novels',json={'title':'Encoder snapshot'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon woke.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    url=f"/api/chapters/{chapter['id']}/jobs"
    assert client.post(url,json={'video_encoder':'unsupported'}).status_code==422
    response=client.post(url,json={'video_encoder':'h264_videotoolbox','max_images':1})
    assert response.status_code==202,response.text
    with Session() as db: assert db.get(Job,response.json()['id']).video_encoder=='h264_videotoolbox'
    assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code==200


def test_worker_passes_saved_encoder_to_simulated_render(client,monkeypatch,tmp_path):
    from pathlib import Path
    from backend.api import main as api
    from backend.jobs import worker
    novel=client.post('/api/novels',json={'title':'Encoder worker'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon woke.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    response=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'video_encoder':'h264_videotoolbox','resolution':'preview'})
    assert response.status_code==202,response.text
    job_id=response.json()['id']
    monkeypatch.setattr(worker,'ROOT',tmp_path);monkeypatch.setattr(api,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'fake audio'))
    class Image:
        def generate(self,prompt,output,check,**kwargs): Path(output).write_bytes(b'fake image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:Image())
    commands=[]
    def simulated(args): commands.append(args);Path(args[-1]).write_bytes(b'fake media')
    monkeypatch.setattr(worker,'run',simulated)
    assert worker.claim()==job_id;worker.execute(job_id)
    assert client.get(f'/api/jobs/{job_id}').json()['status']=='completed'
    import json
    assert json.loads((tmp_path/'episodes'/str(job_id)/'timeline.json').read_text())['video_encoder']=='h264_videotoolbox'
    encoded=[cmd for cmd in commands if '-c:v' in cmd and cmd[cmd.index('-c:v')+1]=='h264_videotoolbox']
    assert encoded and all('-crf' not in cmd and '-preset' not in cmd for cmd in encoded)
