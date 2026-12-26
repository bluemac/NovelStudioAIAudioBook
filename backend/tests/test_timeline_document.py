from copy import deepcopy
from uuid import uuid4
import pytest
from backend.database.db import Session
from backend.models import Job, SoundAsset, ImageAsset
from backend.schemas import Plan
from backend.services.timeline.document import document_from_plan, apply_document


def setup_chapter(client):
    novel=client.post('/api/novels',json={'title':'Versioned timeline'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'First','text':'“Run,” Mira said.\n\nThe sky darkened.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    return novel,chapter,plan


def test_document_roundtrip_preserves_all_plan_fields(client):
    _,chapter,source=setup_chapter(client)
    source['scenes'][0]['continuity']='A prior injury'
    source['scenes'][0]['animation_prompt']='A lantern moves'
    source['scenes'][0]['visual_effects']=['particles']
    plan=Plan.model_validate(source)
    document=document_from_plan(plan,1)
    assert apply_document(plan,document)==plan
    assert document.schema_version==2 and document.timing=='scene-relative'
    assert document.speech[0].kind=='dialogue'


def test_timeline_document_saves_reordered_tracks_and_preserves_jobs(client):
    novel,chapter,source=setup_chapter(client)
    chapter_id=chapter['id']; url=f'/api/chapters/{chapter_id}/timeline-v2'
    original=client.get(url).json(); revision=original['revision']
    queued=client.post(f'/api/chapters/{chapter_id}/jobs',json={'resolution':'preview','expected_plan_revision':revision}).json()
    with Session() as db:
        assert db.get(Job,queued['id']).plan_revision_snapshot==revision
    revised=deepcopy(original)
    revised['scenes'].reverse()
    revised['visual'][0]['visual_prompt']='A changed illustration'
    revised['speech'][0]['text']='Run now,'
    revised['speech'][0]['start_offset']=1.0
    revised['music'][0]['mood']='tense'
    saved=client.put(url,json=revised)
    assert saved.status_code==200,saved.text
    assert saved.json()['timeline']['revision']==revision+1
    saved_plan=saved.json()['plan']
    assert saved_plan['scenes'][1]['visual_prompt']=='A changed illustration'
    assert saved_plan['scenes'][1]['segments'][0]['text']=='Run now,'
    assert saved_plan['scenes'][1]['music_mood']=='tense'
    assert client.put(url,json=revised).status_code==409
    historical=client.get(url+f'/revisions/{revision}').json()
    assert historical==original
    job_timeline=client.get(f"/api/jobs/{queued['id']}/timeline-v2").json()
    assert job_timeline==original
    with Session() as db:
        assert Plan.model_validate_json(db.get(Job,queued['id']).plan_snapshot)==Plan.model_validate(source)
    assert client.post(f"/api/jobs/{queued['id']}/cancel").status_code==200
    new_job=client.post(f'/api/chapters/{chapter_id}/jobs',json={'expected_plan_revision':revision+1}).json()
    with Session() as db:
        plan=Plan.model_validate_json(db.get(Job,new_job['id']).plan_snapshot)
        assert plan.scenes[1].visual_prompt=='A changed illustration'
        assert plan.scenes[1].segments[0].text=='Run now,'
    assert client.post(f"/api/jobs/{new_job['id']}/cancel").status_code==200


def test_document_rejects_invalid_layout_and_timing(client):
    _,chapter,_=setup_chapter(client); url=f"/api/chapters/{chapter['id']}/timeline-v2"
    original=client.get(url).json()
    duplicate=deepcopy(original); duplicate['speech'][1]['id']=duplicate['speech'][0]['id']
    assert client.put(url,json=duplicate).status_code==422
    wrong_version=deepcopy(original); wrong_version['schema_version']=1
    assert client.put(url,json=wrong_version).status_code==422
    missing_music=deepcopy(original); missing_music.pop('episode_music')
    assert client.put(url,json=missing_music).status_code==422
    wrong_scene=deepcopy(original); wrong_scene['speech'][0]['scene_id']=str(uuid4())
    assert client.put(url,json=wrong_scene).status_code==422
    bad_order=deepcopy(original); bad_order['speech'][0]['order']=10
    assert client.put(url,json=bad_order).status_code==422
    invalid=deepcopy(original); invalid['scenes'][0]['target_duration']=1; invalid['speech'][0]['start_offset']=1
    result=client.put(url,json=invalid)
    assert result.status_code==422 and 'target duration' in result.text
    assert client.get(url).json()==original
    missing=deepcopy(original); missing['scenes'].pop()
    assert client.put(url,json=missing).status_code==422


def test_document_rejects_cross_novel_assets_and_handles_legacy_snapshot(client):
    novel,chapter,_=setup_chapter(client)
    other=client.post('/api/novels',json={'title':'Another novel'}).json()
    with Session() as db:
        asset=SoundAsset(novel_id=other['id'],name='Other',path='sounds/other.wav')
        image=ImageAsset(novel_id=other['id'],name='Other image',path='images/other.png')
        db.add_all([asset,image]); db.commit(); asset_id,image_id=asset.id,image.id
    url=f"/api/chapters/{chapter['id']}/timeline-v2"; doc=client.get(url).json()
    doc['sound'].append({'id':str(uuid4()),'scene_id':doc['scenes'][0]['id'],'order':0,'asset_id':asset_id,'offset':0,'volume':0.5,'fade_in':0,'fade_out':0})
    assert client.put(url,json=doc).status_code==400
    image_doc=client.get(url).json(); image_doc['visual'][0]['image_asset_id']=image_id
    assert client.put(url,json=image_doc).status_code==400
    original=client.get(url).json()
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={}).json()
    with Session() as db:
        record=db.get(Job,job['id']); record.plan_revision_snapshot=None; db.commit()
    legacy=client.get(f"/api/jobs/{job['id']}/timeline-v2").json()
    assert legacy['revision'] is None and legacy['scenes']==original['scenes']
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code==200


@pytest.mark.parametrize(('source','expected_music','sine_expected'), [('silence','none',False),('placeholder','synthesized placeholder',True)])
def test_music_choice_is_snapshotted_and_worker_handles_modes_without_provider(client,monkeypatch,tmp_path,source,expected_music,sine_expected):
    import json
    from pathlib import Path
    from backend.jobs import worker
    novel,chapter,_=setup_chapter(client)
    from backend.models import Novel
    with Session() as db:
        db.get(Novel,novel['id']).music_path='missing/should-not-be-read.mp3'; db.commit()
    url=f"/api/chapters/{chapter['id']}/timeline-v2"; doc=client.get(url).json()
    doc['episode_music']['source']=source
    saved=client.put(url,json=doc)
    assert saved.status_code==200 and saved.json()['plan']['music_source']==source
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
    with Session() as db:
        record=db.get(Job,job['id'])
        assert record.music_source==source and record.plan_revision_snapshot==saved.json()['timeline']['revision']
    # The entire renderer and image/speech generation are simulated; no service or FFmpeg is called.
    commands=[]
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args: Path(path).write_bytes(b'fake speech'))
    monkeypatch.setattr(worker,'duration',lambda path:4.0 if Path(path).name.startswith('scene-') else 1.0)
    def fake_run(args):
        commands.append(args)
        Path(args[-1]).write_bytes(b'fake media')
    monkeypatch.setattr(worker,'run',fake_run)
    class FakeImage:
        def generate(self,prompt,output,check):
            check(); output.write_bytes(b'fake image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    assert worker.claim()==job['id']; worker.execute(job['id'])
    state=client.get(f"/api/jobs/{job['id']}").json()
    assert state['status']=='completed',state['error']
    final=next(args for args in commands if args[-1].endswith('/episode.mp4'))
    assert any('sine=frequency' in arg for arg in final) == sine_expected
    if not sine_expected: assert '-af' in final
    manifest=json.loads((tmp_path/'episodes'/str(job['id'])/'timeline.json').read_text())
    assert manifest['music']==expected_music


def test_reorder_speech_across_scenes_and_reject_sound_outside_target(client):
    from backend.models import SoundAsset
    novel,chapter,_=setup_chapter(client)
    url=f"/api/chapters/{chapter['id']}/timeline-v2"; doc=client.get(url).json()
    # Move one speech item into the other scene without changing its stable ID.
    moving=doc['speech'][0]; original_id=moving['id']; moving['scene_id']=doc['scenes'][1]['id']
    for scene in doc['scenes']:
        items=[x for x in doc['speech'] if x['scene_id']==scene['id']]
        for index,item in enumerate(items): item['order']=index
    result=client.put(url,json=doc)
    assert result.status_code==200,result.text
    assert any(item['id']==original_id and item['scene_id']==doc['scenes'][1]['id'] for item in result.json()['timeline']['speech'])
    with Session() as db:
        asset=SoundAsset(novel_id=novel['id'],name='Rain',path='sounds/rain.wav'); db.add(asset); db.commit(); asset_id=asset.id
    current=result.json()['timeline']; current['scenes'][0]['target_duration']=2
    current['sound'].append({'id':str(uuid4()),'scene_id':current['scenes'][0]['id'],'order':0,'asset_id':asset_id,'offset':2,'volume':0.4,'fade_in':0,'fade_out':0})
    invalid=client.put(url,json=current)
    assert invalid.status_code==422 and 'Sound cue' in invalid.text


def test_speaker_review_marker_survives_timeline_save_and_reload(client):
    _, chapter, _ = setup_chapter(client)
    url = f"/api/chapters/{chapter['id']}/timeline-v2"
    timeline = client.get(url).json()
    timeline['speech'][0]['speaker_needs_review'] = True
    saved = client.put(url, json=timeline)
    assert saved.status_code == 200
    assert client.get(url).json()['speech'][0]['speaker_needs_review'] is True
    reviewed = client.get(url).json()
    reviewed['speech'][0]['speaker_needs_review'] = False
    assert client.put(url, json=reviewed).status_code == 200
    assert client.get(url).json()['speech'][0]['speaker_needs_review'] is False


def test_edited_subtitle_survives_timeline_save_without_changing_speech(client):
    _, chapter, _ = setup_chapter(client)
    url = f"/api/chapters/{chapter['id']}/timeline-v2"
    timeline = client.get(url).json()
    original_spoken = timeline['speech'][0]['text']
    timeline['speech'][0]['subtitle_text'] = 'Run, quickly!'
    saved = client.put(url, json=timeline)
    assert saved.status_code == 200
    reloaded = client.get(url).json()
    assert reloaded['speech'][0]['text'] == original_spoken
    assert reloaded['speech'][0]['subtitle_text'] == 'Run, quickly!'


def test_director_omission_review_marker_survives_timeline_save(client):
    _,chapter,_=setup_chapter(client)
    url=f"/api/chapters/{chapter['id']}/timeline-v2"
    timeline=client.get(url).json();timeline['speech'][0]['director_needs_review']=True
    assert client.put(url,json=timeline).status_code==200
    current=client.get(url).json();assert current['speech'][0]['director_needs_review'] is True
    current['speech'][0]['director_needs_review']=False
    assert client.put(url,json=current).status_code==200
    assert client.get(url).json()['speech'][0]['director_needs_review'] is False


@pytest.mark.parametrize('version',[2,3])
def test_older_timeline_clients_cannot_silently_clear_review_markers(client,version):
    _,chapter,_=setup_chapter(client)
    url=f"/api/chapters/{chapter['id']}/timeline-v{version}"
    timeline=client.get(url).json()
    timeline['speech'][0]['director_needs_review']=True
    timeline['speech'][0]['speaker_needs_review']=True
    assert client.put(url,json=timeline).status_code==200
    older=client.get(url).json()
    del older['speech'][0]['director_needs_review'];del older['speech'][0]['speaker_needs_review']
    assert client.put(url,json=older).status_code==200
    speech=client.get(url).json()['speech'][0]
    assert speech['director_needs_review'] is True and speech['speaker_needs_review'] is True
    current=client.get(url).json()
    current['speech'][0]['director_needs_review']=False;current['speech'][0]['speaker_needs_review']=False
    assert client.put(url,json=current).status_code==200
    speech=client.get(url).json()['speech'][0]
    assert speech['director_needs_review'] is False and speech['speaker_needs_review'] is False
