import shutil
import pytest
from backend.database.db import Session
from backend.models import Job
from backend.jobs import worker


def test_scene_duration_pads_audio_without_truncating_speech(client, monkeypatch):
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe, and a local speech engine are required')
    novel = client.post('/api/novels',json={'title':'Scene duration'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The lantern glowed.'}).json()
    plan = client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    path = f"/api/chapters/{chapter['id']}/plan"
    plan['scenes'][0]['target_duration'] = .1
    assert client.put(path,json=plan).status_code == 200
    commands=[]; original_run=worker.run
    def record_run(command):
        commands.append(command)
        return original_run(command)
    monkeypatch.setattr(worker,'run',record_run)
    def render():
        job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview','normalize_audio':True}).json()
        with Session() as db:
            record=db.get(Job,job['id']);record.status='running';db.commit()
        worker.execute(job['id'])
        return client.get(f"/api/jobs/{job['id']}").json()
    failed=render()
    assert failed['status']=='failed' and 'shorter than its measured speech' in failed['error']
    plan['scenes'][0]['target_duration'] = 5
    assert client.put(path,json=plan).status_code == 200
    done=render()
    assert done['status']=='completed',done['error']
    assert 4.95 <= worker.duration(worker.ROOT/'episodes'/str(done['id'])/'episode.mp4') < 5.3
    assert any(any('loudnorm=I=-16' in str(part) and 'alimiter=limit=0.90:level=0' in str(part) for part in command) for command in commands)
    import subprocess, re
    output=subprocess.run([worker.FFMPEG,'-hide_banner','-i',str(worker.ROOT/'episodes'/str(done['id'])/'episode.mp4'),'-vn','-af','volumedetect','-f','null','-'],capture_output=True,text=True,check=True).stderr
    peak=re.search(r'max_volume: ([-0-9.]+) dB',output)
    assert peak and float(peak.group(1)) < 0
    assert client.get(f"/api/jobs/{done['id']}/files/srt").text.strip()
    timeline=client.get(f"/api/jobs/{done['id']}/timeline").json()
    assert timeline['timing_basis']=='measured speech and rendered scene durations'
    scene=timeline['scenes'][0]
    assert scene['start']==0 and 4.95 <= scene['duration'] < 5.3
    assert scene['speech'][0]['kind']=='narration' and 0 <= scene['speech'][0]['start'] < scene['speech'][0]['end'] <= scene['duration']
    plan['scenes'][0]['target_duration'] = -1
    assert client.put(path,json=plan).status_code == 422


def test_sound_cue_after_scene_is_reported(client):
    import io, wave
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe, and a local speech engine are required')
    novel=client.post('/api/novels',json={'title':'Cue timing'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'A bell rang.'}).json()
    audio=io.BytesIO()
    with wave.open(audio,'wb') as wav:
        wav.setparams((1,2,8000,0,'NONE','not compressed'));wav.writeframes(b'\x00\x00'*800)
    sound=client.post(f"/api/novels/{novel['id']}/sounds",data={'name':'Bell'},files={'file':('bell.wav',audio.getvalue(),'audio/wav')}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    plan['scenes'][0]['sound_cues']=[{'asset_id':sound['id'],'offset':100,'volume':0.4}]
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code == 200
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
    with Session() as db:
        record=db.get(Job,job['id']);record.status='running';db.commit()
    worker.execute(job['id'])
    result=client.get(f"/api/jobs/{job['id']}").json()
    assert result['status']=='failed' and 'outside the measured scene duration' in result['error']


def test_segment_start_offsets_are_measured_and_overlaps_fail(client):
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe, and a local speech engine are required')
    novel=client.post('/api/novels',json={'title':'Segment offsets'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Run,” Mira said.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    assert len(plan['scenes'][0]['segments'])>=2
    path=f"/api/chapters/{chapter['id']}/plan"
    plan['scenes'][0]['segments'][0]['start_offset']=1
    plan['scenes'][0]['segments'][1]['start_offset']=1.1
    assert client.put(path,json=plan).status_code==200
    def render():
        job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
        with Session() as db:
            record=db.get(Job,job['id']);record.status='running';db.commit()
        worker.execute(job['id'])
        return client.get(f"/api/jobs/{job['id']}").json()
    failed=render()
    assert failed['status']=='failed' and 'starts before earlier measured speech' in failed['error']
    plan['scenes'][0]['segments'][1]['start_offset']=None
    assert client.put(path,json=plan).status_code==200
    done=render()
    assert done['status']=='completed',done['error']
    timeline=client.get(f"/api/jobs/{done['id']}/timeline").json()
    assert 0.99 <= timeline['scenes'][0]['speech'][0]['start'] <= 1.01
    assert timeline['scenes'][0]['speech'][1]['start'] >= timeline['scenes'][0]['speech'][0]['end']
