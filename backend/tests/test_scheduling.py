from datetime import datetime, timezone
import json
from backend.database.db import Session
from backend.models import Job
from backend.jobs.worker import promote_due_jobs


def create_chapter(client):
    novel=client.post('/api/novels',json={'title':'Scheduled work'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'Chapter','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}"
    assert client.post(base+'/analyze').status_code==200
    return base


def test_schedule_uses_explicit_offset_and_stable_snapshot(client):
    base=create_chapter(client)
    assert client.post(base+'/jobs',json={'scheduled_at':'2030-11-03T01:30:00','max_images':1}).status_code==422
    request={'scheduled_at':'2030-11-03T01:30:00-05:00','max_images':1}
    response=client.post(base+'/jobs',json=request);assert response.status_code==202,response.text
    job=response.json();assert job['status']=='scheduled' and job['scheduled_at'].startswith('2030-11-03T06:30:00')
    plan=client.get(base+'/plan-revisions').json(); plan['plan']['scenes'][0]['visual_prompt']='Newer edit'
    assert client.put(base+'/plan-revisions',json={'expected_revision':plan['current_revision'],'plan':plan['plan']}).status_code==200
    with Session() as db:
        saved=db.get(Job,job['id']);assert json.loads(saved.plan_snapshot)['scenes'][0]['visual_prompt']!='Newer edit'
    assert promote_due_jobs(datetime(2030,11,3,6,29,tzinfo=timezone.utc))==0
    assert promote_due_jobs(datetime(2030,11,3,6,30,tzinfo=timezone.utc))==1
    assert promote_due_jobs(datetime(2030,11,3,6,31,tzinfo=timezone.utc))==0
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='queued'
    client.post(f"/api/jobs/{job['id']}/cancel")


def test_pause_resume_and_conflicting_active_job(client):
    base=create_chapter(client);request={'scheduled_at':'2030-11-03T01:30:00-06:00','max_images':1}
    scheduled=client.post(base+'/jobs',json=request).json();url=f"/api/jobs/{scheduled['id']}"
    assert client.post(url+'/pause').json()['status']=='paused'
    assert promote_due_jobs(datetime(2031,1,1,tzinfo=timezone.utc))==0
    assert client.post(url+'/resume').json()['status']=='scheduled'
    active=client.post(base+'/jobs',json={'max_images':1}).json()
    assert promote_due_jobs(datetime(2031,1,1,tzinfo=timezone.utc))==0
    assert client.get(url).json()['status']=='scheduled'
    assert client.post(f"/api/jobs/{active['id']}/cancel").status_code==200
    assert promote_due_jobs(datetime(2031,1,1,tzinfo=timezone.utc))==1
    assert client.get(url).json()['status']=='queued'
    client.post(url+'/cancel')


def test_two_schedulers_promote_only_once(client):
    from concurrent.futures import ThreadPoolExecutor
    base=create_chapter(client)
    response=client.post(base+'/jobs',json={'scheduled_at':'2030-01-01T00:00:00Z','max_images':1})
    assert response.status_code==202;job_id=response.json()['id']
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:promote_due_jobs(datetime(2031,1,1,tzinfo=timezone.utc)),range(2)))
    assert sorted(results)==[0,1]
    assert client.get(f'/api/jobs/{job_id}').json()['status']=='queued'
    client.post(f'/api/jobs/{job_id}/cancel')


def test_cancel_paused_schedule_and_reject_past_time(client):
    base=create_chapter(client)
    assert client.post(base+'/jobs',json={'scheduled_at':'2000-01-01T00:00:00Z','max_images':1}).status_code==400
    result=client.post(base+'/jobs',json={'scheduled_at':'2030-01-01T00:00:00Z','max_images':1})
    url=f"/api/jobs/{result.json()['id']}"
    assert client.post(url+'/pause').status_code==200
    assert client.post(url+'/cancel').json()['status']=='cancelled'
    assert client.post(url+'/resume').status_code==409
    retry=client.post(url+'/retry')
    assert retry.status_code==409 and 'scheduled for the future' in retry.text
    assert promote_due_jobs(datetime(2031,1,1,tzinfo=timezone.utc))==0


def test_scheduled_batch_is_atomic_and_queues_together(client):
    novel=client.post('/api/novels',json={'title':'Scheduled batch'}).json();base=f"/api/novels/{novel['id']}"
    chapters=[client.post(base+'/chapters',json={'number':i,'title':str(i),'text':'A dragon awoke.'}).json() for i in (1,2)]
    chapter_ids=[c['id'] for c in chapters]
    client.post(f"/api/chapters/{chapter_ids[0]}/analyze")
    request={'chapter_ids':chapter_ids,'scheduled_at':'2030-01-01T00:00:00Z','max_images':1}
    assert client.post(base+'/batch-jobs',json=request).status_code==400
    assert client.get(f"/api/chapters/{chapter_ids[0]}/jobs").json()==[]
    client.post(f"/api/chapters/{chapter_ids[1]}/analyze")
    response=client.post(base+'/batch-jobs',json=request);assert response.status_code==202,response.text
    jobs=response.json();assert len(jobs)==2 and all(j['status']=='scheduled' for j in jobs)
    assert promote_due_jobs(datetime(2031,1,1,tzinfo=timezone.utc))==2
    for job in jobs:
        assert client.get(f"/api/jobs/{job['id']}").json()['status']=='queued'
        client.post(f"/api/jobs/{job['id']}/cancel")


def test_expired_approval_blocks_due_and_queued_jobs(client):
    from datetime import timedelta
    from backend.jobs import worker
    base=create_chapter(client)
    request={'scheduled_at':'2030-01-01T00:00:00Z','approval_expires_at':'2030-01-02T00:00:00Z','max_images':1}
    job=client.post(base+'/jobs',json=request).json()
    assert promote_due_jobs(datetime(2031,1,1,tzinfo=timezone.utc))==0
    state=client.get(f"/api/jobs/{job['id']}").json();assert state['status']=='failed' and 'expired' in state['error']
    immediate=client.post(base+'/jobs',json={'max_images':1}).json()
    with Session() as db:
        row=db.get(Job,immediate['id']);row.approval_expires_at=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(seconds=1);db.commit()
    assert worker.claim('owner') is None
    state=client.get(f"/api/jobs/{immediate['id']}").json();assert state['status']=='failed' and 'expired' in state['error']
    assert client.post(f"/api/jobs/{immediate['id']}/retry").status_code==409


def test_expired_schedules_fail_even_when_chapter_is_busy_or_schedule_paused(client):
    base=create_chapter(client)
    request={'scheduled_at':'2030-01-01T00:00:00Z','approval_expires_at':'2030-01-02T00:00:00Z','max_images':1}
    blocked=client.post(base+'/jobs',json=request).json()
    active=client.post(base+'/jobs',json={'max_images':1}).json()
    paused_base=create_chapter(client)
    paused=client.post(paused_base+'/jobs',json=request).json()
    assert client.post(f"/api/jobs/{paused['id']}/pause").status_code==200
    assert promote_due_jobs(datetime(2031,1,1,tzinfo=timezone.utc))==0
    for job in (blocked, paused):
        state=client.get(f"/api/jobs/{job['id']}").json()
        assert state['status']=='failed' and 'expired' in state['error']
        assert client.post(f"/api/jobs/{job['id']}/resume").status_code==409
    assert client.get(f"/api/jobs/{active['id']}").json()['status']=='queued'
    chapter_id=int(base.split('/')[3])
    with Session() as db:
        from backend.models import Chapter
        assert db.get(Chapter,chapter_id).status=='queued'
    assert client.post(f"/api/jobs/{active['id']}/cancel").status_code==200


def test_invalid_scheduled_settings_mark_current_chapter_failed(client):
    base=create_chapter(client)
    job=client.post(base+'/jobs',json={'scheduled_at':'2030-01-01T00:00:00Z','max_images':1}).json()
    with Session() as db:
        row=db.get(Job,job['id']);row.image_config='{"provider":"unsupported"}';db.commit()
    assert promote_due_jobs(datetime(2031,1,1,tzinfo=timezone.utc))==0
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='failed'
    with Session() as db:
        from backend.models import Chapter
        assert db.get(Chapter,int(base.split('/')[3])).status=='failed'
