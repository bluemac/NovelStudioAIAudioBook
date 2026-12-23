"""Crossfade graph and timing verification with simulated media tools only."""
import hashlib
import json
from pathlib import Path
import pytest
from backend.services.animation import overlapping_scenes_graph, visual_crossfade_graph, visual_cuts_graph


def test_crossfade_graph_and_timing_validation():
    graph=overlapping_scenes_graph([2,1.5,2],[.5,0])
    assert 'xfade=transition=fade:duration=0.500000:offset=1.500000' in graph
    assert 'acrossfade=d=0.500000' in graph
    assert 'concat=n=2:v=0:a=1' in graph and 'trim=duration=5.000000' in graph
    with pytest.raises(ValueError,match='too short'): overlapping_scenes_graph([1,1,1],[.6,.6])
    with pytest.raises(ValueError): overlapping_scenes_graph([1,2],[2])


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -float('inf')])
def test_nonfinite_timing_never_reaches_graphs(value):
    with pytest.raises(ValueError, match='finite'): overlapping_scenes_graph([1, value], [0])
    with pytest.raises(ValueError, match='finite'): overlapping_scenes_graph([1, 1], [value])
    with pytest.raises(ValueError, match='finite'): visual_crossfade_graph([1, value], [0])
    with pytest.raises(ValueError, match='finite'): visual_crossfade_graph([1, 1], [value])
    with pytest.raises(ValueError): visual_cuts_graph(['static', 'static'], [0, value], 1280, 720, 2, 'cut')


def test_nonfinite_estimates_cannot_enter_plan_or_timeline():
    from pydantic import ValidationError
    from backend.agents.director.director import analyze
    from backend.schemas import Plan
    from backend.services.timeline.document import TimelineDocument, document_from_plan
    plan = analyze(1, 'The gate opened.', 'fantasy')
    plan_data = plan.model_dump()
    plan_data['scenes'][0]['estimated_duration'] = float('nan')
    with pytest.raises(ValidationError): Plan.model_validate(plan_data)
    timeline_data = document_from_plan(plan, 1).model_dump()
    timeline_data['scenes'][0]['estimated_duration'] = float('inf')
    with pytest.raises(ValidationError): TimelineDocument.model_validate(timeline_data)


def test_overlap_timing_and_speech_protection_without_ffmpeg(client,monkeypatch,tmp_path):
    from backend.jobs import worker
    from backend.api import main
    monkeypatch.setattr(main,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'True crossfade'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'First scene.\n\nSecond scene.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    assert len(plan['scenes'])==2
    from backend.database.db import Session
    from backend.models import SoundAsset
    with Session() as db:
        sound=SoundAsset(novel_id=novel['id'],name='Effect',path='sounds/test.wav')
        db.add(sound);db.commit();sound_id=sound.id
    (tmp_path/'sounds').mkdir();(tmp_path/'sounds/test.wav').write_bytes(b'audio')
    plan['scenes'][0]['sound_cues']=[{'asset_id':sound_id,'offset':0,'volume':.4}]
    plan['scenes'][0]['sound_gain']=.5
    plan['scenes'][0]['target_duration']=2
    plan['scenes'][0]['overlap_to_next']=.5
    plan['scenes'][1]['segments'][0]['start_offset']=.5
    save=f"/api/chapters/{chapter['id']}/plan"
    assert client.put(save,json=plan).status_code==200
    half_key=hashlib.sha256(b'silence-v1:0.500000').hexdigest()+'.wav'
    def fake_duration(path):
        name=Path(path).name
        if name==half_key: return .5
        if name in ('scene-0000-padded.wav','scene-0000-effects.wav','scene-0000.mp4'): return 2.0
        if name in ('scene-0001.wav','scene-0001.mp4'): return 1.5
        return 1.0
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'duration',fake_duration)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'speech'))
    class FakeImage:
        def generate(self,prompt,output,check): check(); output.write_bytes(b'image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    commands=[]
    def fake_run(args): commands.append(args);Path(args[-1]).write_bytes(b'media')
    monkeypatch.setattr(worker,'run',fake_run)
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
    assert worker.claim()==job['id'];worker.execute(job['id'])
    state=client.get(f"/api/jobs/{job['id']}").json();assert state['status']=='completed',state['error']
    folder=tmp_path/'episodes'/str(job['id']); manifest=json.loads((folder/'timeline.json').read_text())
    assert manifest['duration']==3 and manifest['scenes'][1]['start']==1.5
    assert manifest['scenes'][0]['speech'][0]['end']==1 and manifest['scenes'][1]['speech'][0]['start']==2
    assert '00:00:02,000' in (folder/'episode.srt').read_text()
    assert any('acrossfade=d=0.500000' in arg for cmd in commands for arg in cmd)
    assert any('volume=0.2' in arg for cmd in commands for arg in cmd)
    assert manifest['scenes'][0]['sound_cues'][0]['track_gain']==.5
    # Incoming dialogue at scene start would be attenuated, so production must stop.
    plan['scenes'][1]['segments'][0]['start_offset']=0
    assert client.put(save,json=plan).status_code==200
    rejected=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'})
    assert rejected.status_code==400 and 'leading silence' in rejected.text
    # Speech continuing into the outgoing fade is rejected too.
    plan['scenes'][1]['segments'][0]['start_offset']=.5
    plan['scenes'][0]['segments'][0]['start_offset']=1
    assert client.put(save,json=plan).status_code==200
    bad=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
    assert worker.claim()==bad['id'];worker.execute(bad['id'])
    state=client.get(f"/api/jobs/{bad['id']}").json()
    assert state['status']=='failed' and 'speech enters the outgoing transition' in state['error']


def test_rejects_incompatible_transitions_and_preserves_legacy_document_fields(client):
    novel=client.post('/api/novels',json={'title':'Transitions'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'First.\n\nSecond.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    plan['scenes'][0]['overlap_to_next']=.5;plan['scenes'][0]['sound_gain']=.6
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    url=f"/api/chapters/{chapter['id']}/timeline-v2"; doc=client.get(url).json()
    for scene in doc['scenes']: scene.pop('overlap_to_next');scene.pop('sound_gain')
    result=client.put(url,json=doc);assert result.status_code==200,result.text
    assert result.json()['plan']['scenes'][0]['overlap_to_next']==.5
    assert result.json()['plan']['scenes'][0]['sound_gain']==.6
    plan['scenes'][0]['visual_crossfade_to_next']=.5
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==422


def test_ffprobe_rejects_nonfinite_zero_and_timeouts_without_running_it(monkeypatch):
    import subprocess
    from types import SimpleNamespace
    from backend.jobs import worker
    for value in ('NaN','inf','0','-1','not-a-number'):
        monkeypatch.setattr(worker.subprocess,'run',lambda *args,**kwargs:SimpleNamespace(stdout=value))
        with pytest.raises(RuntimeError,match='valid media duration'):worker.duration('/tmp/fake.wav')
    def timeout(*args,**kwargs):raise subprocess.TimeoutExpired(args[0],30)
    monkeypatch.setattr(worker.subprocess,'run',timeout)
    with pytest.raises(RuntimeError,match='fake.wav'):worker.duration('/tmp/fake.wav')
