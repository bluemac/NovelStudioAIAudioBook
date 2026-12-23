import shutil
import pytest
from backend.database.db import Session
from backend.models import Job
from backend.jobs import worker


def test_selected_speech_regeneration_reuses_cache_after_failure(client, monkeypatch):
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe, and a local speech engine are required')
    novel=client.post('/api/novels',json={'title':'Speech regeneration'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Run,” Mira said.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    assert len(plan['scenes'][0]['segments']) >= 2
    path=f"/api/chapters/{chapter['id']}/jobs"
    assert client.post(path,json={'regenerate_speech':[{'scene':0,'segment':99}]}).status_code==400
    assert client.post(path,json={'regenerate_speech':[{'scene':0,'segment':0},{'scene':0,'segment':0}]}).status_code==422
    calls=[]; original_speech=worker.media.speech
    def speech(*args,**kwargs):
        calls.append(args[0]); return original_speech(*args,**kwargs)
    monkeypatch.setattr(worker.media,'speech',speech)
    def execute_job(job):
        with Session() as db:
            record=db.get(Job,job['id']);record.status='running';db.commit()
        worker.execute(job['id'])
        return client.get(f"/api/jobs/{job['id']}").json()
    first=client.post(path,json={'resolution':'preview','embed_subtitles':True}).json()
    assert execute_job(first)['status']=='completed'
    import json, subprocess
    output = subprocess.run([worker.FFPROBE, '-v','error','-show_entries','stream=codec_type,codec_name','-of','json',str(worker.ROOT / 'episodes' / str(first['id']) / 'episode.mp4')],capture_output=True,text=True,check=True)
    assert any(stream['codec_type']=='subtitle' and stream['codec_name']=='mov_text' for stream in json.loads(output.stdout)['streams'])
    calls.clear()
    from uuid import uuid4
    item_id=plan['scenes'][0]['segments'][0]['id']
    assert client.post(path,json={'regenerate_speech_ids':[str(uuid4())]}).status_code==400
    assert client.post(path,json={'regenerate_speech_ids':[item_id,item_id]}).status_code==422
    second=client.post(path,json={'resolution':'preview','regenerate_speech_ids':[item_id]}).json()
    real_run=worker.run;failed=[False]
    def fail_video_once(command):
        if '-c:v' in command and not failed[0]:
            failed[0]=True; raise RuntimeError('Simulated rendering failure')
        return real_run(command)
    monkeypatch.setattr(worker,'run',fail_video_once)
    assert execute_job(second)['status']=='failed'
    assert calls == [plan['scenes'][0]['segments'][0]['text']]
    assert client.post(f"/api/jobs/{second['id']}/retry").status_code==200
    assert execute_job(second)['status']=='completed'
    assert calls == [plan['scenes'][0]['segments'][0]['text']]
    assert client.get(f"/api/jobs/{first['id']}/files/mp4").status_code==200
    assert client.get(f"/api/jobs/{second['id']}/files/srt").text.strip()


def test_subtitle_text_cannot_break_cue_structure():
    assert worker.subtitle_text('Hello\n\n2\n00:00:01,000 --> 00:00:02,000\n<i>world</i>') == 'Hello 2 00:00:01,000 → 00:00:02,000 &lt;i&gt;world&lt;/i&gt;'


def test_subtitle_override_does_not_change_spoken_segment():
    from backend.schemas import Segment
    segment=Segment(kind='dialogue',speaker='Mira',text='Run now!')
    assert worker.segment_subtitle(segment)=='Run now!'
    segment.subtitle_text='Run, quickly!'
    assert worker.segment_subtitle(segment)=='Run, quickly!'
    assert segment.text=='Run now!'
    segment.subtitle_text=''
    assert worker.segment_subtitle(segment)==''
