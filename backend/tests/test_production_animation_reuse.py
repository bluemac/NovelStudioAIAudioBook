"""Cross-revision animation reuse is limited to verified, compatible paid work."""
import hashlib
import json

import pytest

from backend.database.db import Session
from backend.jobs.worker import compatible_paid_animation
from backend.models import Job, ProviderAttempt
from backend.services.cache_integrity import ensure_cache_integrity


def test_reuse_requires_matching_completed_attempt_and_preserves_uncertain_requests(client, tmp_path):
    novel = client.post('/api/novels', json={'title': 'Animation reuse fixture'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={
        'number': 1, 'title': 'One', 'text': 'A small bird crosses the sky.'}).json()
    with Session() as db:
        old = Job(chapter_id=chapter['id'], status='completed')
        new = Job(chapter_id=chapter['id'], status='failed')
        db.add_all([old, new]); db.flush()
        old_id, new_id = old.id, new.id
        identity = {'job': old_id, 'scene': 'scene-1', 'image_sha256': 'abc',
                    'prompt': 'A bird flies.', 'duration': 6, 'settings': {'provider': 'runpod_hailuo'}, 'clip_duration': 6}
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        db.add(ProviderAttempt(job_id=old_id, provider='runpod_hailuo', category='video',
            item_key='scene:scene-1', request_hash=digest, estimate_micros=1, reserved_micros=1,
            status='response_received'))
        db.commit()
    cached = tmp_path / f'video-{digest}.mp4'
    cached.write_bytes(b'synthetic cache bytes; not media')
    identity['job'] = new_id
    assert compatible_paid_animation(tmp_path, identity, 'scene:scene-1', lambda: None) is None
    ensure_cache_integrity(cached, 'animation')
    assert compatible_paid_animation(tmp_path, identity, 'scene:scene-1', lambda: None) == (cached, old_id)
    assert compatible_paid_animation(tmp_path, {**identity, 'prompt': 'Different direction'}, 'scene:scene-1', lambda: None) is None
    with Session() as db:
        db.add(ProviderAttempt(job_id=new_id, provider='runpod_hailuo', category='video',
            item_key='scene:scene-1', request_hash='0'*64, estimate_micros=1, reserved_micros=1,
            status='uncertain'))
        db.commit()
    assert compatible_paid_animation(tmp_path, identity, 'scene:scene-1', lambda: None) is None


def test_reuse_detects_changed_cache(client, tmp_path):
    novel = client.post('/api/novels', json={'title': 'Changed cache fixture'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={
        'number': 1, 'title': 'One', 'text': 'A door opens.'}).json()
    with Session() as db:
        old = Job(chapter_id=chapter['id'], status='completed')
        new = Job(chapter_id=chapter['id'], status='failed')
        db.add_all([old, new]); db.flush()
        identity = {'job': old.id, 'scene': 'one'}
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        db.add(ProviderAttempt(job_id=old.id, provider='runpod_hailuo', category='video',
            item_key='scene:one', request_hash=digest, estimate_micros=1, reserved_micros=1,
            status='confirmed'))
        identity['job'] = new.id
        db.commit()
    cached = tmp_path / f'video-{digest}.mp4'
    cached.write_bytes(b'original synthetic bytes'); ensure_cache_integrity(cached, 'animation')
    cached.write_bytes(b'changed synthetic bytes')
    with pytest.raises(ValueError, match='changed'):
        compatible_paid_animation(tmp_path, identity, 'scene:one', lambda: None)


def test_animation_regeneration_requires_approved_allocation(client):
    from backend.schemas import Plan, Scene, Segment
    novel = client.post('/api/novels', json={'title': 'Animation selection fixture'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={
        'number': 1, 'title': 'One', 'text': 'The door opens.'}).json()
    plan = Plan(scenes=[Scene(id='one', chapter_id=chapter['id'], description='A door',
        visual_prompt='A door', segments=[Segment(kind='narration', speaker='Narrator', text='The door opens.')])])
    saved = client.put(f"/api/chapters/{chapter['id']}/plan", json=plan.model_dump(mode='json'))
    assert saved.status_code == 200
    scene_id = str(plan.scenes[0].timeline_id)
    result = client.post(f"/api/chapters/{chapter['id']}/jobs", json={
        'animation_mode': 'economy', 'regenerate_animation_scene_ids': [scene_id]})
    assert result.status_code == 400
    assert 'approve an animation allocation' in result.json()['detail']
    duplicate = client.post(f"/api/chapters/{chapter['id']}/jobs", json={
        'regenerate_animation_scene_ids': [scene_id, scene_id]})
    assert duplicate.status_code == 422


def test_selected_animation_is_saved_only_for_approved_allocation(client, monkeypatch):
    from uuid import uuid4
    for key, value in {'VIDEO_PROVIDER':'runpod_hailuo', 'MONTHLY_BUDGET_USD':'5',
        'RUNPOD_VIDEO_6S_MAX_COST_USD':'0.20', 'RUNPOD_VIDEO_10S_MAX_COST_USD':'0.40',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true', 'RUNPOD_API_KEY':'fixture'}.items():
        monkeypatch.setenv(key, value)
    novel=client.post('/api/novels', json={'title':'Selected animation fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}"
    plan=client.post(path+'/analyze').json()
    plan['scenes'][0]['animation_prompt']='The gate opens';plan['scenes'][0]['animation_priority']=8
    assert client.put(path+'/plan',json=plan).status_code==200
    revision=client.get(path+'/plan-revisions').json()['current_revision']
    allocation=client.post(path+'/animation-estimate',json={'mode':'cinematic','max_seconds':6,'max_cost_micros':200000,'expected_plan_revision':revision}).json()
    estimate=client.get(path+'/estimate',params={'animation_mode':'cinematic','max_animated_seconds':6,'max_animation_cost_micros':200000}).json()
    body={'expected_plan_revision':revision,'animation_mode':'cinematic','max_animated_seconds':6,
        'max_animation_cost_micros':200000,'animation_estimate_token':allocation['estimate_token'],
        'resolution':'720p','max_cost':'0.2','approved_estimate_token':estimate['estimate_token'],'paid_confirmed':True}
    invalid=client.post(path+'/jobs',json={**body,'regenerate_animation_scene_ids':[str(uuid4())]})
    assert invalid.status_code==400 and 'no approved allocation' in invalid.json()['detail']
    selected=allocation['allocations'][0]['scene_id']
    result=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={**body,'regenerate_animation_scene_ids':[selected]})
    assert result.status_code==202,result.text
    with Session() as db:
        assert json.loads(db.get(Job,result.json()['id']).animation_snapshot)['regenerate_scene_ids']==[selected]
    assert client.post(f"/api/jobs/{result.json()['id']}/cancel").status_code==200


def test_checked_scene_drives_allocation_quote_and_job(client, monkeypatch):
    from uuid import uuid4
    for key,value in {'VIDEO_PROVIDER':'runpod_hailuo','MONTHLY_BUDGET_USD':'5',
        'RUNPOD_VIDEO_6S_MAX_COST_USD':'0.20','RUNPOD_VIDEO_10S_MAX_COST_USD':'0.40',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNPOD_API_KEY':'fixture'}.items():
        monkeypatch.setenv(key,value)
    novel=client.post('/api/novels',json={'title':'Preferred animation fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'First scene.\n\nSecond scene.'}).json()
    path=f"/api/chapters/{chapter['id']}"
    plan=client.post(path+'/analyze').json()
    assert len(plan['scenes'])>=2
    for scene in plan['scenes']:
        scene['animation_prompt']='A slow camera movement';scene['estimated_duration']=10
    plan['scenes'][0]['animation_priority']=9;plan['scenes'][1]['animation_priority']=1
    assert client.put(path+'/plan',json=plan).status_code==200
    revision=client.get(path+'/plan-revisions').json()['current_revision']
    scene_id=plan['scenes'][1]['timeline_id']
    selection={'mode':'full','max_seconds':10,'max_cost_micros':400000,'expected_plan_revision':revision,'preferred_scene_ids':[scene_id]}
    allocation=client.post(path+'/animation-estimate',json=selection)
    assert allocation.status_code==200,allocation.text
    assert allocation.json()['allocations'][0]['scene_id']==scene_id
    params={'animation_mode':'full','max_animated_seconds':10,'max_animation_cost_micros':400000,'regenerate_animation_scene_ids':scene_id}
    estimate=client.get(path+'/estimate',params=params)
    assert estimate.status_code==200,estimate.text
    body={'expected_plan_revision':revision,'animation_mode':'full','max_animated_seconds':10,
        'max_animation_cost_micros':400000,'animation_estimate_token':allocation.json()['estimate_token'],
        'resolution':'720p','max_cost':'0.4','approved_estimate_token':estimate.json()['estimate_token'],
        'paid_confirmed':True,'regenerate_animation_scene_ids':[scene_id]}
    stale=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={**body,'regenerate_animation_scene_ids':[plan['scenes'][0]['timeline_id']]})
    assert stale.status_code==409
    result=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json=body)
    assert result.status_code==202,result.text
    with Session() as db:
        snapshot=json.loads(db.get(Job,result.json()['id']).animation_snapshot)
        assert snapshot['allocations'][0]['scene_id']==scene_id
    assert client.post(f"/api/jobs/{result.json()['id']}/cancel").status_code==200
