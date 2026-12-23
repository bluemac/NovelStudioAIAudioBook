from types import SimpleNamespace
import pytest
from backend.services.audio_integrity import used_audio_paths, snapshot_audio_hashes, verify_audio_hashes


def test_audio_snapshots_cover_used_tracks_but_skip_fully_regenerated_cues(tmp_path):
    cue=lambda ident,asset:SimpleNamespace(id=ident,asset_id=asset)
    scene=SimpleNamespace(sound_cues=[cue('regen',1),cue('reuse',2)],music_clips=[cue('musicclip',3)])
    plan=SimpleNamespace(scenes=[scene])
    paths=used_audio_paths(plan,{'1':'missing.wav','2':'sound.wav','3':'clip.wav'}, {'regen':{}},'novel','score.wav')
    assert paths=={'sound:2':'sound.wav','sound:3':'clip.wav','music':'score.wav'}
    for filename in paths.values(): (tmp_path/filename).write_bytes(filename.encode())
    expected=snapshot_audio_hashes(tmp_path,paths)
    verify_audio_hashes(tmp_path,paths,expected)
    (tmp_path/'score.wav').write_bytes(b'changed')
    with pytest.raises(ValueError,match='audio asset changed'):
        verify_audio_hashes(tmp_path,paths,expected)
    with pytest.raises(ValueError,match='snapshot is invalid'):
        verify_audio_hashes(tmp_path,paths,{})
    (tmp_path/'sound.wav').unlink()
    with pytest.raises(ValueError,match='audio asset is unavailable'):
        snapshot_audio_hashes(tmp_path,paths)


def test_regenerated_cue_asset_is_still_included_if_another_track_uses_it():
    cue=lambda ident,asset:SimpleNamespace(id=ident,asset_id=asset)
    plan=SimpleNamespace(scenes=[SimpleNamespace(sound_cues=[cue('regen',1)],music_clips=[cue('clip',1)])])
    assert used_audio_paths(plan,{'1':'shared.wav'},{'regen':{}},'silence',None)=={'sound:1':'shared.wav'}


def test_audio_hashing_preserves_cancellation(tmp_path):
    (tmp_path/'sound.wav').write_bytes(b'x' * (2 * 1024 * 1024))
    def cancel(): raise InterruptedError('Cancelled by user')
    with pytest.raises(InterruptedError,match='Cancelled'):
        snapshot_audio_hashes(tmp_path,{'sound:1':'sound.wav'},cancel)


def test_changed_music_fails_before_voice_or_render(client, monkeypatch, tmp_path):
    from backend.api import main
    from backend.database.db import Session
    from backend.jobs import worker
    from backend.models import Novel
    monkeypatch.setattr(main,'ROOT',tmp_path);monkeypatch.setattr(worker,'ROOT',tmp_path)
    music=tmp_path/'score.wav';music.write_bytes(b'first audio')
    novel=client.post('/api/novels',json={'title':'Music integrity'}).json()
    with Session() as db:
        db.get(Novel,novel['id']).music_path='score.wav';db.commit()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A star fell.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    queued=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'})
    assert queued.status_code==202,queued.text
    assert 'audio_hashes_snapshot' not in queued.json()
    music.write_bytes(b'other audio')
    monkeypatch.setattr(worker,'voice_provider',lambda *args: (_ for _ in ()).throw(AssertionError('voice must not run')))
    monkeypatch.setattr(worker,'run',lambda *args: (_ for _ in ()).throw(AssertionError('render must not run')))
    job_id=queued.json()['id'];assert worker.claim()==job_id;worker.execute(job_id)
    state=client.get(f'/api/jobs/{job_id}').json()
    assert state['status']=='failed' and 'audio asset changed' in state['error']


def test_worker_cancellation_during_asset_preflight_stops_before_generation(client, monkeypatch, tmp_path):
    from backend.api import main
    from backend.database.db import Session
    from backend.jobs import worker
    from backend.models import Novel
    monkeypatch.setattr(main, 'ROOT', tmp_path);monkeypatch.setattr(worker, 'ROOT', tmp_path)
    (tmp_path/'score.wav').write_bytes(b'music')
    novel=client.post('/api/novels',json={'title':'Cancel asset check'}).json()
    with Session() as db:
        db.get(Novel,novel['id']).music_path='score.wav';db.commit()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A star fell.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
    monkeypatch.setattr(worker, 'checkpoint', lambda *args: (_ for _ in ()).throw(InterruptedError('Cancelled by user')))
    monkeypatch.setattr(worker, 'voice_provider', lambda *args: pytest.fail('voice must not run'))
    assert worker.claim()==job['id'];worker.execute(job['id'])
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='cancelled'
    assert not list((tmp_path/'cache').glob(f"job-{job['id']}-inputs-*"))


def test_missing_regenerable_sound_can_be_queued_for_regeneration(client, monkeypatch, tmp_path):
    import json
    from uuid import uuid4
    from backend.api import main
    from backend.database.db import Session
    from backend.models import Job, SoundAsset
    monkeypatch.setattr(main,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Recoverable sound'}).json()
    with Session() as db:
        sound=SoundAsset(novel_id=novel['id'],name='Rain',path='missing.wav',source_type='procedural',
                         generation_json=json.dumps({'algorithm':'procedural-v2','kind':'rain','duration':.5,'seed':1}))
        db.add(sound);db.commit();sound_id=sound.id
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Rain fell.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    cue_id=str(uuid4());plan['scenes'][0]['sound_cues']=[{'id':cue_id,'asset_id':sound_id,'offset':0}]
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    url=f"/api/chapters/{chapter['id']}/jobs"
    assert client.post(url,json={}).status_code==400
    response=client.post(url,json={'regenerate_sound_ids':[cue_id]})
    assert response.status_code==202,response.text
    with Session() as db: assert json.loads(db.get(Job,response.json()['id']).audio_hashes_snapshot)=={}
    assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code==200
