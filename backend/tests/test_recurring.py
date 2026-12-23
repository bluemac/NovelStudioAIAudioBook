"""Recurrence tests use only simulated jobs and never generate media."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import pytest

from backend.database.db import Session
from backend.jobs.worker import promote_due_jobs
from backend.models import Job


START = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=7)

def scheduled(client, expires=None):
    if expires is None: expires = (START + timedelta(days=31)).isoformat()
    novel = client.post('/api/novels', json={'title': 'Recurring'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={
        'number': 1, 'title': 'Chapter', 'text': 'The dragon awoke.'}).json()
    base = f"/api/chapters/{chapter['id']}"
    assert client.post(base + '/analyze').status_code == 200
    response = client.post(base + '/jobs', json={'scheduled_at': START.isoformat(),
        'approval_expires_at': expires, 'max_images': 1})
    assert response.status_code == 202, response.text
    return response.json()


def create(client, job_id, **overrides):
    return client.post('/api/recurring-series', json={'template_job_id': job_id,
        'interval_hours': 24, 'max_occurrences': 3, **overrides})


def test_recurring_snapshot_and_duplicate_prevention(client):
    original = scheduled(client)
    response = create(client, original['id']); assert response.status_code == 201, response.text
    series_id = response.json()['id']
    assert create(client, original['id']).status_code == 409
    now = START
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: promote_due_jobs(now), range(2))) == [0, 1]
    series = client.get(f'/api/recurring-series/{series_id}').json()
    assert [item['number'] for item in series['occurrences']] == [1, 2]
    second_id = series['occurrences'][1]['job_id']
    with Session() as db:
        template, second = db.get(Job, original['id']), db.get(Job, second_id)
        assert template.plan_snapshot == second.plan_snapshot
        assert template.voice_config == second.voice_config
        assert template.voice_overrides_snapshot == second.voice_overrides_snapshot
        assert template.image_hashes_snapshot == second.image_hashes_snapshot
        assert template.audio_hashes_snapshot == second.audio_hashes_snapshot
        assert template.image_config == second.image_config
        assert template.video_encoder == second.video_encoder
        assert second.status == 'scheduled'
    client.post(f'/api/recurring-series/{series_id}/cancel')
    client.post(f"/api/jobs/{original['id']}/cancel")


def test_recurring_skips_backlog_and_is_bounded(client):
    original = scheduled(client)
    series_id = create(client, original['id'], max_occurrences=5).json()['id']
    assert promote_due_jobs(START + timedelta(days=2, hours=5)) == 1
    series = client.get(f'/api/recurring-series/{series_id}').json()
    assert [item['number'] for item in series['occurrences']] == [1, 4]
    client.post(f"/api/jobs/{original['id']}/cancel")
    assert promote_due_jobs(START + timedelta(days=5)) == 1
    series = client.get(f'/api/recurring-series/{series_id}').json()
    assert series['status'] == 'exhausted'
    assert len(series['occurrences']) == 2
    client.post(f"/api/jobs/{series['occurrences'][-1]['job_id']}/cancel")


def test_recurring_pause_resume_cancel_and_approval(client):
    original = scheduled(client)
    assert create(client, original['id'], max_occurrences=32).status_code == 400
    series_id = create(client, original['id']).json()['id']
    url = f'/api/recurring-series/{series_id}'
    assert client.post(url + '/pause').json()['status'] == 'paused'
    assert client.post(f"/api/jobs/{original['id']}/resume").status_code == 409
    assert promote_due_jobs(START + timedelta(days=1)) == 0
    assert client.post(url + '/resume').json()['status'] == 'active'
    assert client.post(url + '/cancel').json()['status'] == 'cancelled'
    assert client.get(f"/api/jobs/{original['id']}").json()['status'] == 'cancelled'
    from backend.models import Chapter
    with Session() as db: assert db.get(Chapter, original['chapter_id']).status == 'cancelled'
    assert client.post(url + '/resume').status_code == 409


def test_recurring_expiration_disables_paused_series(client):
    original = scheduled(client, (START + timedelta(days=3)).isoformat())
    series_id = create(client, original['id']).json()['id']
    url = f'/api/recurring-series/{series_id}'
    client.post(url + '/pause')
    assert promote_due_jobs(START + timedelta(days=4)) == 0
    assert client.get(url).json()['status'] == 'expired'
    assert client.post(url + '/resume').status_code == 409


@pytest.mark.parametrize('invalid_field', ['approval', 'snapshot'])
def test_recurring_resume_rejects_damaged_template(client, invalid_field):
    original=scheduled(client)
    series_id=create(client,original['id']).json()['id']
    url=f'/api/recurring-series/{series_id}'
    assert client.post(url+'/pause').status_code==200
    with Session() as db:
        template=db.get(Job, original['id'])
        if invalid_field=='approval': template.approval_expires_at=None
        else: template.plan_snapshot='{invalid'
        db.commit()
    response=client.post(url+'/resume')
    assert response.status_code==409
    assert client.get(url).json()['status']=='paused'
    assert client.get(f"/api/jobs/{original['id']}").json()['status']=='paused'


def test_recurring_rejects_missing_approval_and_regeneration(client):
    original = scheduled(client)
    with Session() as db:
        row = db.get(Job, original['id']); row.approval_expires_at = None; db.commit()
    assert create(client, original['id']).status_code == 400
    with Session() as db:
        row = db.get(Job, original['id']); row.approval_expires_at = (START + timedelta(days=31)).replace(tzinfo=None)
        row.regenerate_images = json.dumps([0]); db.commit()
    assert create(client, original['id']).status_code == 400
    client.post(f"/api/jobs/{original['id']}/cancel")

def test_cancelling_future_occurrence_ends_series(client):
    original = scheduled(client)
    series_id = create(client, original['id']).json()['id']
    assert client.post(f"/api/jobs/{original['id']}/cancel").status_code == 200
    assert client.get(f'/api/recurring-series/{series_id}').json()['status'] == 'cancelled'
    assert promote_due_jobs(START) == 0


def test_cancel_after_concurrent_promotion_keeps_successor_series_active(client, monkeypatch):
    from backend.api import main
    original=scheduled(client)
    series_id=create(client,original['id']).json()['id']
    original_require=main.require
    def promote_after_read(db, cls, item_id):
        item=original_require(db, cls, item_id)
        if cls is Job and item_id==original['id']:
            assert promote_due_jobs(START)==1
        return item
    monkeypatch.setattr(main,'require',promote_after_read)
    assert client.post(f"/api/jobs/{original['id']}/cancel").status_code==200
    series=client.get(f'/api/recurring-series/{series_id}').json()
    assert series['status']=='active'
    assert [occurrence['status'] for occurrence in series['occurrences']]==['cancelled','scheduled']
    assert client.post(f'/api/recurring-series/{series_id}/cancel').status_code==200


@pytest.mark.parametrize(('series_status', 'expected_job'), [('cancelled', 'cancelled'), ('paused', 'paused')])
def test_inactive_series_never_promotes_stray_scheduled_occurrence(client, series_status, expected_job):
    from backend.models import RecurringSeries
    original = scheduled(client)
    series_id = create(client, original['id']).json()['id']
    # Simulate interrupted or legacy state in which the series state was
    # changed but its pending occurrence was not updated.
    with Session() as db:
        db.get(RecurringSeries, series_id).status = series_status
        db.commit()
    assert promote_due_jobs(START) == 0
    assert client.get(f"/api/jobs/{original['id']}").json()['status'] == expected_job
    assert client.get(f'/api/recurring-series/{series_id}').json()['status'] == series_status


@pytest.mark.parametrize(('image_config','message'), [
    ('{invalid', 'invalid saved image settings'),
    (json.dumps({'provider':'openai','openai_model':'test','price_micros':1000}), 'Paid generation is disabled'),
])
def test_unpromotable_scheduled_snapshot_marks_series_failed(client, image_config, message):
    original = scheduled(client)
    series_id = create(client, original['id']).json()['id']
    with Session() as db:
        db.get(Job, original['id']).image_config = image_config
        db.commit()
    assert promote_due_jobs(START) == 0
    series = client.get(f'/api/recurring-series/{series_id}').json()
    assert series['status'] == 'failed'
    assert len(series['occurrences']) == 1
    job = client.get(f"/api/jobs/{original['id']}").json()
    assert job['status'] == 'failed' and message in job['error']
    assert promote_due_jobs(START + timedelta(days=1)) == 0


@pytest.mark.parametrize('field', ['plan_snapshot', 'plan_revision_snapshot', 'voices_snapshot', 'voice_config', 'image_hashes_snapshot', 'audio_hashes_snapshot'])
def test_recurring_rejects_legacy_incomplete_template(client, field):
    original = scheduled(client)
    with Session() as db:
        setattr(db.get(Job, original['id']), field, None)
        db.commit()
    response = create(client, original['id'])
    assert response.status_code == 400
    assert 'complete valid job snapshot' in response.text
    client.post(f"/api/jobs/{original['id']}/cancel")


def test_recurring_fails_closed_if_template_snapshot_becomes_invalid(client):
    original = scheduled(client)
    series_id = create(client, original['id']).json()['id']
    with Session() as db:
        db.get(Job, original['id']).audio_hashes_snapshot = None
        db.commit()
    assert promote_due_jobs(START) == 0
    series = client.get(f'/api/recurring-series/{series_id}').json()
    assert series['status'] == 'failed'
    assert len(series['occurrences']) == 1
    job = client.get(f"/api/jobs/{original['id']}").json()
    assert job['status'] == 'failed' and 'snapshot' in job['error']
    with Session() as db:
        db.get(Job, original['id']).scheduled_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
        db.commit()
    retry = client.post(f"/api/jobs/{original['id']}/retry")
    assert retry.status_code == 409 and 'snapshot' in retry.text


def test_recurring_rejects_malformed_hash_mapping(client):
    original = scheduled(client)
    with Session() as db:
        row = db.get(Job, original['id'])
        row.image_assets_snapshot = json.dumps({'42': 'novels/1/image.png'})
        row.image_hashes_snapshot = json.dumps({'42': 'not-a-sha256'})
        db.commit()
    response = create(client, original['id'])
    assert response.status_code == 400
    assert 'complete valid job snapshot' in response.text
    client.post(f"/api/jobs/{original['id']}/cancel")


def test_recurring_rejects_music_source_inconsistent_with_plan(client):
    original = scheduled(client)
    with Session() as db:
        row = db.get(Job, original['id'])
        row.music_source = 'silence' if row.music_source != 'silence' else 'placeholder'
        db.commit()
    assert create(client, original['id']).status_code == 400
    client.post(f"/api/jobs/{original['id']}/cancel")


def test_recurring_paid_template_remains_forbidden(client):
    original = scheduled(client)
    with Session() as db:
        db.get(Job, original['id']).image_config = json.dumps({'provider':'openai','openai_model':'test','price_micros':1000})
        db.commit()
    assert create(client, original['id']).status_code == 403
    client.post(f"/api/jobs/{original['id']}/cancel")


def test_recurring_does_not_promote_changed_occurrence(client):
    original = scheduled(client)
    series_id = create(client, original['id']).json()['id']
    assert promote_due_jobs(START) == 1
    series = client.get(f'/api/recurring-series/{series_id}').json()
    next_id = series['occurrences'][1]['job_id']
    client.post(f"/api/jobs/{original['id']}/cancel")
    with Session() as db:
        db.get(Job, next_id).narrator_volume = 1.5
        db.commit()
    assert promote_due_jobs(START + timedelta(days=1)) == 0
    assert client.get(f'/api/recurring-series/{series_id}').json()['status'] == 'failed'
    assert client.get(f'/api/jobs/{next_id}').json()['status'] == 'failed'
    with Session() as db:
        db.get(Job, next_id).scheduled_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
        db.commit()
    retry = client.post(f'/api/jobs/{next_id}/retry')
    assert retry.status_code == 409 and 'snapshot' in retry.text


def test_recurring_retry_cannot_change_approved_limit(client):
    original = scheduled(client)
    series_id = create(client, original['id']).json()['id']
    assert promote_due_jobs(START) == 1
    assert client.post(f"/api/jobs/{original['id']}/cancel").status_code == 200
    # Promotion above uses a simulated future clock; retry uses the real clock.
    with Session() as db:
        db.get(Job, original['id']).scheduled_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
        db.commit()
    response = client.post(f"/api/jobs/{original['id']}/retry", json={'max_images':original['max_images'] + 1})
    assert response.status_code == 409
    assert 'approved image limit' in response.text
    assert client.post(f"/api/jobs/{original['id']}/retry").status_code == 200
    client.post(f"/api/jobs/{original['id']}/cancel")
    client.post(f'/api/recurring-series/{series_id}/cancel')


@pytest.mark.parametrize('action', ['pause', 'cancel'])
def test_recurring_retry_cannot_bypass_inactive_series(client, action):
    original = scheduled(client)
    series_id = create(client, original['id']).json()['id']
    assert promote_due_jobs(START) == 1
    assert client.post(f"/api/jobs/{original['id']}/cancel").status_code == 200
    with Session() as db:
        db.get(Job, original['id']).scheduled_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
        db.commit()
    assert client.post(f'/api/recurring-series/{series_id}/{action}').status_code == 200
    response = client.post(f"/api/jobs/{original['id']}/retry")
    assert response.status_code == 409 and 'series is not active' in response.text
    if action == 'pause':
        assert client.post(f'/api/recurring-series/{series_id}/resume').status_code == 200
        assert client.post(f"/api/jobs/{original['id']}/retry").status_code == 200
        assert client.post(f"/api/jobs/{original['id']}/cancel").status_code == 200
        assert client.post(f'/api/recurring-series/{series_id}/cancel').status_code == 200


def test_retry_remains_available_when_series_is_naturally_exhausted(client):
    original = scheduled(client)
    series_id = create(client, original['id'], max_occurrences=2).json()['id']
    assert promote_due_jobs(START) == 1
    next_id = client.get(f'/api/recurring-series/{series_id}').json()['occurrences'][1]['job_id']
    assert client.post(f"/api/jobs/{original['id']}/cancel").status_code == 200
    assert promote_due_jobs(START + timedelta(days=1)) == 1
    assert client.get(f'/api/recurring-series/{series_id}').json()['status'] == 'exhausted'
    assert client.post(f'/api/jobs/{next_id}/cancel').status_code == 200
    with Session() as db:
        db.get(Job, next_id).scheduled_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
        db.commit()
    assert client.post(f'/api/jobs/{next_id}/retry').status_code == 200
    assert client.post(f'/api/jobs/{next_id}/cancel').status_code == 200


def test_queued_occurrence_expiry_updates_exhausted_series(client):
    from backend.jobs import worker
    original = scheduled(client)
    series_id = create(client, original['id'], max_occurrences=2).json()['id']
    assert promote_due_jobs(START) == 1
    next_id = client.get(f'/api/recurring-series/{series_id}').json()['occurrences'][1]['job_id']
    assert client.post(f"/api/jobs/{original['id']}/cancel").status_code == 200
    assert promote_due_jobs(START + timedelta(days=1)) == 1
    assert client.get(f'/api/recurring-series/{series_id}').json()['status'] == 'exhausted'
    with Session() as db:
        db.get(Job, next_id).approval_expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        db.commit()
    assert worker.claim() is None
    assert client.get(f'/api/jobs/{next_id}').json()['status'] == 'failed'
    assert client.get(f'/api/recurring-series/{series_id}').json()['status'] == 'expired'


def test_keyed_series_creation_replays_and_rejects_changed_content(client):
    from uuid import uuid4
    original = scheduled(client)
    token = str(uuid4())
    headers = {'Idempotency-Key': token}
    body = {'template_job_id': original['id'], 'interval_hours': 24, 'max_occurrences': 3}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post('/api/recurring-series', json=body, headers=headers), range(2)))
    assert [response.status_code for response in responses] == [201, 201]
    series_id = responses[0].json()['id']
    assert responses[1].json()['id'] == series_id
    receipt = client.get(f'/api/creation-receipts/{token}')
    assert receipt.json() == {'status': 'committed', 'scope': f"recurring:{original['id']}", 'resource_ids': [series_id]}
    assert client.post('/api/recurring-series', json={**body, 'interval_hours': 25}, headers=headers).status_code == 409
    assert client.post(f'/api/creation-receipts/{token}/abandon', json={'scope': f"recurring:{original['id']}"}).status_code == 409
    client.post(f'/api/recurring-series/{series_id}/cancel')


def test_abandoned_series_request_cannot_start_late(client):
    from uuid import uuid4
    original = scheduled(client)
    token = str(uuid4())
    scope = f"recurring:{original['id']}"
    assert client.post(f'/api/creation-receipts/{token}/abandon', json={'scope': scope}).status_code == 200
    response = client.post('/api/recurring-series', headers={'Idempotency-Key': token}, json={
        'template_job_id': original['id'], 'interval_hours': 24, 'max_occurrences': 3})
    assert response.status_code == 409
    assert not any(series['template_job_id'] == original['id'] for series in client.get('/api/recurring-series').json())
    client.post(f"/api/jobs/{original['id']}/cancel")


def test_series_receipt_rejects_replaced_record(client):
    from uuid import uuid4
    from backend.models import RecurringSeries
    original = scheduled(client)
    token = str(uuid4())
    response = client.post('/api/recurring-series', headers={'Idempotency-Key': token}, json={
        'template_job_id': original['id'], 'interval_hours': 24, 'max_occurrences': 3})
    assert response.status_code == 201
    series_id = response.json()['id']
    with Session() as db:
        db.get(RecurringSeries, series_id).creation_marker = str(uuid4())
        db.commit()
    assert client.get(f'/api/creation-receipts/{token}').status_code == 410
    assert client.post('/api/recurring-series', headers={'Idempotency-Key': token}, json={
        'template_job_id': original['id'], 'interval_hours': 24, 'max_occurrences': 3}).status_code == 410
    client.post(f'/api/recurring-series/{series_id}/cancel')


def test_stale_recurring_control_cannot_apply_after_status_cycles(client):
    original = scheduled(client)
    series = create(client, original['id']).json()
    url = f"/api/recurring-series/{series['id']}"
    initial = series['revision']
    paused = client.post(url + '/pause', json={'expected_revision': initial}).json()
    assert paused['revision'] > initial
    active = client.post(url + '/resume', json={'expected_revision': paused['revision']}).json()
    assert active['revision'] > paused['revision']
    delayed = client.post(url + '/pause', json={'expected_revision': initial})
    assert delayed.status_code == 409
    assert client.get(url).json()['status'] == 'active'
    assert client.post(url + '/cancel', json={'expected_revision': active['revision']}).status_code == 200


def test_worker_series_transition_advances_control_revision(client):
    original = scheduled(client)
    series = create(client, original['id']).json()
    assert promote_due_jobs(START + timedelta(days=4)) == 1
    updated = client.get(f"/api/recurring-series/{series['id']}").json()
    assert updated['status'] == 'exhausted'
    assert updated['revision'] > series['revision']
    assert client.post(f"/api/recurring-series/{series['id']}/pause", json={'expected_revision': series['revision']}).status_code == 409
    client.post(f"/api/jobs/{original['id']}/cancel")
