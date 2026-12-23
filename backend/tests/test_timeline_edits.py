import json
from uuid import uuid4
from backend.database.db import Session
from backend.models import Job


def test_timeline_patch_revision_snapshots_and_atomic_validation(client):
    novel = client.post('/api/novels', json={'title':'Timeline edit'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'number':1,'title':'One','text':'“Run,” Mira said.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    url = f"/api/chapters/{chapter['id']}/timeline"
    timeline = client.get(url).json()
    tracks = {track['kind']:track['items'] for track in timeline['tracks']}
    visual_id, speech_id = tracks['visual'][0]['id'], tracks['dialogue'][0]['id']
    job = client.post(f"/api/chapters/{chapter['id']}/jobs", json={'resolution':'preview'}).json()
    payload = {'expected_revision':timeline['revision'],'edits':[
        {'kind':'visual','id':visual_id,'visual_prompt':'A silver lighthouse','target_duration':42},
        {'kind':'speech','id':speech_id,'text':'Run now,','start_offset':1,'volume':0.5}]}
    result = client.patch(url, json=payload)
    assert result.status_code == 200, result.text
    assert result.json()['timeline']['revision'] == timeline['revision'] + 1
    plan = result.json()['plan']
    assert plan['scenes'][0]['visual_prompt'] == 'A silver lighthouse'
    assert plan['scenes'][0]['segments'][0]['start_offset'] == 1
    assert client.patch(url, json=payload).status_code == 409
    with Session() as db:
        assert json.loads(db.get(Job,job['id']).plan_snapshot)['scenes'][0]['visual_prompt'] != 'A silver lighthouse'
    revision = result.json()['timeline']['revision']
    invalid = {'expected_revision':revision,'edits':[{'kind':'visual','id':visual_id,'visual_prompt':'Uncommitted'}, {'kind':'speech','id':str(uuid4()),'text':'Missing'}]}
    assert client.patch(url,json=invalid).status_code == 422
    assert client.get(url).json()['revision'] == revision
    assert client.get(f"/api/chapters/{chapter['id']}/plan-revisions").json()['plan']['scenes'][0]['visual_prompt'] == 'A silver lighthouse'
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code == 200


def test_timeline_patch_rejects_invalid_and_cross_novel_assets(client):
    novel = client.post('/api/novels', json={'title':'Timeline validation'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'number':1,'title':'One','text':'A lantern glowed.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    url = f"/api/chapters/{chapter['id']}/timeline"
    timeline=client.get(url).json(); visual=timeline['tracks'][0]['items'][0]['id']; rev=timeline['revision']
    def patch(edit): return client.patch(url,json={'expected_revision':rev,'edits':[edit]})
    assert patch({'kind':'visual','id':visual,'image_asset_id':999999}).status_code == 400
    assert patch({'kind':'visual','id':visual,'target_duration':-1}).status_code == 422
    assert patch({'kind':'visual','id':visual,'unexpected':1}).status_code == 422
    assert patch({'kind':'visual','id':visual}).status_code == 422
    assert client.get(url).json()['revision'] == rev


def test_timeline_sound_edits_validate_asset_scope(client):
    from backend.models import ImageAsset, SoundAsset
    a = client.post('/api/novels', json={'title':'Timeline asset owner'}).json()
    b = client.post('/api/novels', json={'title':'Other asset owner'}).json()
    chapter = client.post(f"/api/novels/{a['id']}/chapters", json={'number':1,'title':'One','text':'Rain fell.'}).json()
    plan = client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    with Session() as db:
        good = SoundAsset(novel_id=a['id'], name='Rain', path='sound/rain.wav')
        bad = SoundAsset(novel_id=b['id'], name='Wind', path='sound/wind.wav')
        image = ImageAsset(novel_id=b['id'], name='Other', path='images/other.png')
        db.add_all([good, bad, image]); db.commit(); good_id, bad_id, image_id = good.id, bad.id, image.id
    cue_id = str(uuid4())
    plan['scenes'][0]['sound_cues'] = [{'id':cue_id,'asset_id':good_id,'offset':0,'volume':0.4}]
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code == 200
    url = f"/api/chapters/{chapter['id']}/timeline"
    timeline=client.get(url).json(); rev=timeline['revision']
    visual=next(t['items'][0]['id'] for t in timeline['tracks'] if t['kind']=='visual')
    assert client.patch(url,json={'expected_revision':rev,'edits':[{'kind':'sound','id':cue_id,'asset_id':bad_id}]}).status_code == 400
    assert client.patch(url,json={'expected_revision':rev,'edits':[{'kind':'visual','id':visual,'image_asset_id':image_id}]}).status_code == 400
    result=client.patch(url,json={'expected_revision':rev,'edits':[{'kind':'sound','id':cue_id,'offset':1.5,'volume':0.7,'fade_in':0.2}]})
    assert result.status_code == 200
    sound=next(t['items'][0] for t in result.json()['timeline']['tracks'] if t['kind']=='sound')
    assert sound['id']==cue_id and sound['start_offset']==1.5 and sound['volume']==0.7 and sound['fade_in']==0.2
