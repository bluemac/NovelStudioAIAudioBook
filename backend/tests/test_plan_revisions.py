import json
from backend.database.db import Session
from backend.models import Job


def test_plan_revisions_preserve_queued_snapshots_and_reject_stale_edits(client):
    novel = client.post('/api/novels',json={'title':'Revisions'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'First','number':1,'text':'The lantern glowed.'}).json()
    url=f"/api/chapters/{chapter['id']}/plan-revisions"
    assert client.get(url).json()['current_revision'] == 0
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    assert client.get(url).json()['current_revision'] == 1
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'}).json()
    plan['scenes'][0]['visual_prompt']='A revised image'
    saved=client.put(url,json={'expected_revision':1,'plan':plan})
    assert saved.status_code==200 and saved.json()['current_revision']==2
    assert client.put(url,json={'expected_revision':1,'plan':plan}).status_code==409
    assert client.post(f"/api/chapters/{chapter['id']}/jobs",json={'expected_plan_revision':1}).status_code==409
    state=client.get(url).json()
    assert [r['version'] for r in state['revisions']]==[2,1]
    assert state['plan']['scenes'][0]['visual_prompt']=='A revised image'
    with Session() as db:
        assert json.loads(db.get(Job,job['id']).plan_snapshot)['scenes'][0]['visual_prompt']!='A revised image'
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code==200
    # Legacy plan saves also advance revisions and cannot evade the conflict check.
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    assert client.get(url).json()['current_revision']==3
    assert client.put(url,json={'expected_revision':2,'plan':plan}).status_code==409


def test_timeline_tracks_keep_item_ids_across_edits_and_legacy_reads(client):
    from backend.schemas import Plan
    novel=client.post('/api/novels',json={'title':'Timeline identities'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Run,” Mira said.\n\nThe sky darkened.'}).json()
    assert client.get(f"/api/chapters/{chapter['id']}/timeline").status_code==400
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    timeline=client.get(f"/api/chapters/{chapter['id']}/timeline").json()
    assert timeline['unit']=='seconds' and timeline['timing']=='scene-relative'
    tracks={track['kind']:track['items'] for track in timeline['tracks']}
    assert len(tracks['visual'])==2 and tracks['dialogue'][0]['speaker']=='Mira'
    speech_id=tracks['dialogue'][0]['id']; visual_id=tracks['visual'][0]['id']
    assert tracks['dialogue'][0]['start_offset'] is None
    plan['scenes'].reverse()
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    changed={track['kind']:track['items'] for track in client.get(f"/api/chapters/{chapter['id']}/timeline").json()['tracks']}
    assert changed['dialogue'][0]['id']==speech_id and changed['dialogue'][0]['scene_index']==1
    assert changed['visual'][1]['id']==visual_id
    # Historical snapshots without IDs are resolved deterministically at read time.
    for scene in plan['scenes']:
        scene.pop('timeline_id')
        for segment in scene['segments']: segment.pop('id')
    legacy=json.dumps(plan)
    assert Plan.model_validate_json(legacy).model_dump_json()==Plan.model_validate_json(legacy).model_dump_json()
    duplicate=client.get(f"/api/chapters/{chapter['id']}/plan-revisions").json()['plan']
    duplicate['scenes'][0]['segments'][0]['id']=duplicate['scenes'][1]['segments'][0]['id']
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=duplicate).status_code==422


def test_image_regeneration_uses_stable_scene_id_after_reorder(client):
    from uuid import uuid4
    novel=client.post('/api/novels',json={'title':'Stable image selection'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'First scene.\n\nSecond scene.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    scene_id=plan['scenes'][0]['timeline_id']
    plan['scenes'].reverse()
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    path=f"/api/chapters/{chapter['id']}/jobs"
    assert client.post(path,json={'regenerate_image_scene_ids':[str(uuid4())]}).status_code==400
    assert client.post(path,json={'regenerate_image_scene_ids':[scene_id,scene_id]}).status_code==422
    job=client.post(path,json={'regenerate_image_scene_ids':[scene_id]}).json()
    with Session() as db:
        assert json.loads(db.get(Job,job['id']).regenerate_images)==[1]
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code==200
