"""Offline multitrack API and simulated worker coverage; no media tools run."""
import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
from backend.database.db import Session
from backend.models import ImageAsset, SoundAsset, Job
from backend.services.audio_mixing import multitrack_music_filter
from backend.services.animation import visual_cuts_graph
from backend.tests.test_timeline_document import setup_chapter


def test_multitrack_revisions_and_asset_ownership(client, monkeypatch, tmp_path):
    from backend.api import main
    monkeypatch.setattr(main,'ROOT',tmp_path)
    (tmp_path/'images').mkdir()
    (tmp_path/'images/cut.png').write_bytes(b'fixture image')
    (tmp_path/'sounds').mkdir()
    (tmp_path/'sounds/music.wav').write_bytes(b'fixture audio')
    novel, chapter, _ = setup_chapter(client)
    other = client.post('/api/novels', json={'title':'Other'}).json()
    with Session() as db:
        image = ImageAsset(novel_id=novel['id'], name='Cut', path='images/cut.png')
        sound = SoundAsset(novel_id=novel['id'], name='Music', path='sounds/music.wav')
        foreign = ImageAsset(novel_id=other['id'], name='Foreign', path='images/foreign.png')
        db.add_all([image, sound, foreign]); db.commit()
        image_id, sound_id, foreign_id = image.id, sound.id, foreign.id
    url = f"/api/chapters/{chapter['id']}/timeline-v3"
    doc = client.get(url).json(); scene_id = doc['scenes'][0]['id']; revision = doc['revision']
    doc['visual_cuts'] = [{'id':str(uuid4()),'scene_id':scene_id,'offset':0.5,'image_asset_id':image_id,'camera':'static'}]
    doc['music_clips'] = [{'id':str(uuid4()),'scene_id':scene_id,'asset_id':sound_id,'offset':0,'duration':0.5,'volume':0.3,'fade_in':0.1,'fade_out':0.1},
                          {'id':str(uuid4()),'scene_id':scene_id,'asset_id':sound_id,'offset':0.25,'duration':0.5,'volume':0.2,'fade_in':0,'fade_out':0}]
    bad = deepcopy(doc); bad['visual_cuts'][0]['image_asset_id'] = foreign_id
    assert client.put(url,json=bad).status_code == 400
    bad = deepcopy(doc); bad['visual_cuts'].append({**bad['visual_cuts'][0], 'id':str(uuid4())})
    assert client.put(url,json=bad).status_code == 422
    saved=client.put(url,json=doc); assert saved.status_code == 200, saved.text
    assert saved.json()['timeline']['music_clips'] == doc['music_clips']
    assert client.put(url,json=doc).status_code == 409
    assert client.get(url+f'/revisions/{revision}').json()['visual_cuts'] == []
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'expected_plan_revision':revision+1}).json()
    assert client.get(f"/api/jobs/{job['id']}/timeline-v3").json() == saved.json()['timeline']
    with Session() as db:
        record=db.get(Job,job['id'])
        assert json.loads(record.image_assets_snapshot)[str(image_id)] == 'images/cut.png'
        assert json.loads(record.sound_snapshot)[str(sound_id)] == 'sounds/music.wav'
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code == 200
    # The older editor must preserve the advanced tracks when editing other fields.
    old_url=f"/api/chapters/{chapter['id']}/timeline-v2"
    old=client.get(old_url).json(); old['visual'][0]['camera']='pan left'
    assert client.put(old_url,json=old).status_code==200
    assert client.get(url).json()['visual_cuts']==doc['visual_cuts']


def test_multitrack_simulated_worker(client, monkeypatch, tmp_path):
    from backend.jobs import worker
    from backend.api import main
    monkeypatch.setattr(main,'ROOT',tmp_path)
    novel, chapter, _ = setup_chapter(client)
    (tmp_path/'images').mkdir(); (tmp_path/'sounds').mkdir()
    (tmp_path/'images/cut.png').write_bytes(b'image')
    (tmp_path/'sounds/music.wav').write_bytes(b'audio')
    with Session() as db:
        image=ImageAsset(novel_id=novel['id'],name='Cut',path='images/cut.png')
        sound=SoundAsset(novel_id=novel['id'],name='Music',path='sounds/music.wav')
        db.add_all([image,sound]); db.commit(); image_id,sound_id=image.id,sound.id
    url=f"/api/chapters/{chapter['id']}/timeline-v3"; doc=client.get(url).json()
    scene_id=doc['scenes'][0]['id']; doc['episode_music']['source']='silence'
    doc['visual_cuts']=[{'id':str(uuid4()),'scene_id':scene_id,'offset':0.5,'image_asset_id':image_id,'camera':'static'}]
    doc['music_clips']=[{'id':str(uuid4()),'scene_id':scene_id,'asset_id':sound_id,'offset':0.25,'duration':0.5,'volume':0.3,'fade_in':0.1,'fade_out':0.1}]
    saved=client.put(url,json=doc); assert saved.status_code==200,saved.text
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
    commands=[]; monkeypatch.setattr(worker,'ROOT',tmp_path)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args: Path(path).write_bytes(b'speech'))
    monkeypatch.setattr(worker,'duration',lambda path:4.0 if Path(path).name.startswith('scene-') else 1.0)
    def fake_run(args):
        commands.append(args); Path(args[-1]).write_bytes(b'media')
    monkeypatch.setattr(worker,'run',fake_run)
    class FakeImage:
        def generate(self,prompt,output,check): check(); output.write_bytes(b'image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    assert worker.claim()==job['id']; worker.execute(job['id'])
    state=client.get(f"/api/jobs/{job['id']}").json(); assert state['status']=='completed',state['error']
    assert any('concat=n=2:v=1:a=0' in arg for cmd in commands for arg in cmd)
    assert any('adelay=250:all=1' in arg and 'sidechaincompress' in arg for cmd in commands for arg in cmd)
    manifest=json.loads((tmp_path/'episodes'/str(job['id'])/'timeline.json').read_text())
    assert manifest['scenes'][0]['visual_cuts'][0]['start']==0.5
    assert manifest['music_clips'][0]['start']==0.25


def test_graphs_validate_and_mix_overlapping_music():
    import pytest
    with pytest.raises(ValueError): visual_cuts_graph(['static','static'],[0,2],1280,720,2,'cut')
    graph=visual_cuts_graph(['static','pan left'],[0,1],1280,720,2,'fade',True)
    assert 'concat=n=2:v=1:a=0' in graph and '[2:v]' in graph
    clips=[{'start':0,'duration':2,'volume':0.5,'fade_in':0,'fade_out':1},
           {'start':1,'duration':2,'volume':0.2,'fade_in':0.1,'fade_out':0}]
    graph=multitrack_music_filter(clips,False,0,4,'alimiter')
    assert '[1:a]' in graph and '[2:a]' in graph and 'adelay=1000:all=1' in graph


def test_plan_revision_rejects_sound_and_speech_outside_target(client):
    _, chapter, plan = setup_chapter(client)
    url=f"/api/chapters/{chapter['id']}/plan-revisions"
    revision=client.get(url).json()['current_revision']
    speech=deepcopy(plan); speech['scenes'][0]['target_duration']=1; speech['scenes'][0]['segments'][0]['start_offset']=1
    result=client.put(url,json={'expected_revision':revision,'plan':speech})
    assert result.status_code==422 and 'Speech starts outside' in result.text
    sound=deepcopy(plan); sound['scenes'][0]['target_duration']=1
    sound['scenes'][0]['sound_cues']=[{'asset_id':1,'offset':1}]
    result=client.put(url,json={'expected_revision':revision,'plan':sound})
    assert result.status_code==422 and 'Sound cue starts outside' in result.text


def test_studio_plan_save_rejects_foreign_track_assets(client):
    _, chapter, plan = setup_chapter(client)
    other = client.post('/api/novels',json={'title':'Foreign owner'}).json()
    with Session() as db:
        image=ImageAsset(novel_id=other['id'],name='Foreign',path='images/foreign.png')
        sound=SoundAsset(novel_id=other['id'],name='Foreign',path='sounds/foreign.wav')
        db.add_all([image,sound]); db.commit(); image_id,sound_id=image.id,sound.id
    url=f"/api/chapters/{chapter['id']}/plan-revisions"
    revision=client.get(url).json()['current_revision']
    bad=deepcopy(plan); bad['scenes'][0]['visual_cuts']=[{'id':str(uuid4()),'offset':0.5,'image_asset_id':image_id,'camera':'static'}]
    assert client.put(url,json={'expected_revision':revision,'plan':bad}).status_code==400
    bad=deepcopy(plan); bad['scenes'][0]['music_clips']=[{'id':str(uuid4()),'offset':0,'duration':1,'asset_id':sound_id}]
    assert client.put(url,json={'expected_revision':revision,'plan':bad}).status_code==400
    assert client.get(url).json()['current_revision']==revision
