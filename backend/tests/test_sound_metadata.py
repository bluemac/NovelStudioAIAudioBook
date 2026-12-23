"""Sound rights notes are user-supplied and snapshotted; no provider calls."""
import json
from uuid import uuid4
from backend.database.db import Session
from backend.models import SoundAsset, Job


def test_sound_metadata_owned_validated_and_snapshotted(client, monkeypatch, tmp_path):
    from backend.api import main
    monkeypatch.setattr(main,'ROOT',tmp_path)
    (tmp_path/'sounds').mkdir();(tmp_path/'sounds/rain.wav').write_bytes(b'fixture audio')
    novel=client.post('/api/novels',json={'title':'Sound notes'}).json()
    other=client.post('/api/novels',json={'title':'Other novel'}).json()
    with Session() as db:
        asset=SoundAsset(novel_id=novel['id'], name='Rain', path='sounds/rain.wav')
        db.add(asset); db.commit(); sound_id=asset.id
    endpoint=f"/api/novels/{novel['id']}/sounds/{sound_id}/metadata"
    notes={'creator':' Artist ', 'source_description':' Library ', 'license_description':' By permission ', 'attribution':' Credit artist '}
    assert client.put(f"/api/novels/{other['id']}/sounds/{sound_id}/metadata",json=notes).status_code==404
    assert client.put(endpoint,json={**notes,'attribution':'x'*1001}).status_code==422
    response=client.put(endpoint,json=notes)
    assert response.status_code==200 and response.json()['creator']=='Artist'
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Rain fell.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    plan['scenes'][0]['sound_cues']=[{'id':str(uuid4()),'asset_id':sound_id,'offset':0}]
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'max_images':1})
    assert job.status_code==202,job.text
    assert 'sound_metadata_snapshot' not in job.json()
    assert client.put(endpoint,json={**notes,'creator':'New creator'}).status_code==200
    with Session() as db:
        snapshot=json.loads(db.get(Job,job.json()['id']).sound_metadata_snapshot)
        assert snapshot[str(sound_id)]['creator']=='Artist'
        assert snapshot[str(sound_id)]['license_description']=='By permission'
    assert client.post(f"/api/jobs/{job.json()['id']}/cancel").status_code==200


def test_novel_music_metadata_snapshot_and_stale_track_guard(client, monkeypatch, tmp_path):
    from backend.api import main
    monkeypatch.setattr(main,'ROOT',tmp_path)
    (tmp_path/'novels').mkdir();(tmp_path/'novels/track.wav').write_bytes(b'fixture music')
    from backend.models import Novel
    novel=client.post('/api/novels',json={'title':'Music notes'}).json()
    with Session() as db:
        record=db.get(Novel,novel['id']); record.music_path='novels/track.wav'; db.commit()
    endpoint=f"/api/novels/{novel['id']}/music/metadata"
    notes={'expected_music_path':'novels/track.wav','creator':'Composer','source_description':'Original','license_description':'Licensed','attribution':'Credit composer'}
    assert client.put(endpoint,json={**notes,'expected_music_path':'old.wav'}).status_code==409
    assert client.put(endpoint,json=notes).status_code==200
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'The moon rose.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    response=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'max_images':1})
    assert response.status_code==202,response.text
    assert client.put(endpoint,json={**notes,'creator':'New composer'}).status_code==200
    with Session() as db:
        snapshot=json.loads(db.get(Job,response.json()['id']).music_metadata_snapshot)
        assert snapshot['creator']=='Composer' and snapshot['license_description']=='Licensed'
    assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code==200
    assert client.delete(f"/api/novels/{novel['id']}/music").json()['music_metadata']=='{}'
    assert client.put(endpoint,json=notes).status_code==409


def test_replacing_music_clears_old_rights_notes(client, monkeypatch):
    from backend.api import main
    from backend.models import Novel
    novel=client.post('/api/novels',json={'title':'Music replacement'}).json()
    with Session() as db:
        record=db.get(Novel,novel['id']); record.music_path='old.wav'; record.music_metadata='{"creator":"Old composer"}'; db.commit()
    async def fake_store(novel_id, file, **kwargs): return 'new.wav'
    monkeypatch.setattr(main,'store_music',fake_store)
    response=client.post(f"/api/novels/{novel['id']}/music",files={'file':('new.wav',b'not decoded in this test','audio/wav')})
    assert response.status_code==200
    assert response.json()['music_path']=='new.wav' and response.json()['music_metadata']=='{}'
    stale=client.put(f"/api/novels/{novel['id']}/music/metadata",json={'expected_music_path':'old.wav'})
    assert stale.status_code==409
