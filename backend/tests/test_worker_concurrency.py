import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pytest
from PIL import Image
from backend.jobs.locks import cache_lock
from backend.jobs.provider_limits import provider_slot


def test_cache_lock_prevents_duplicate_generation_and_honors_cancellation(tmp_path):
    path=tmp_path/'image';calls=[];started=threading.Barrier(2)
    def produce(_):
        started.wait()
        with cache_lock(path):
            if not path.exists():
                calls.append(1);time.sleep(.03);path.write_text('complete')
        return path.read_text()
    with ThreadPoolExecutor(max_workers=2) as pool: assert list(pool.map(produce,range(2)))==['complete','complete']
    assert len(calls)==1
    with pytest.raises(InterruptedError):
        with cache_lock(path,lambda:(_ for _ in ()).throw(InterruptedError())): pass


def test_provider_concurrency_and_cancellation(monkeypatch):
    monkeypatch.setenv('NOVELSTUDIO_TESTPROVIDER_CONCURRENCY','1')
    inside=0;maximum=0;guard=threading.Lock();started=threading.Barrier(2)
    def work(_):
        nonlocal inside,maximum
        started.wait()
        with provider_slot('testprovider'):
            with guard: inside+=1;maximum=max(maximum,inside)
            time.sleep(.03)
            with guard: inside-=1
    with ThreadPoolExecutor(max_workers=2) as pool: list(pool.map(work,range(2)))
    assert maximum==1
    with pytest.raises(InterruptedError):
        with provider_slot('testprovider',lambda:(_ for _ in ()).throw(InterruptedError())): pass


def test_concurrent_jobs_share_cache_and_publish_separate_outputs(client,monkeypatch,tmp_path):
    from backend.jobs import worker
    from backend.api import main as api
    novel=client.post('/api/novels',json={'title':'Parallel simulated jobs'}).json()
    chapters=[client.post(f"/api/novels/{novel['id']}/chapters",json={'number':n,'title':str(n),'text':'A dragon awoke.'}).json() for n in (1,2)]
    for chapter in chapters: assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    jobs=[client.post(f"/api/chapters/{chapter['id']}/jobs",json={'max_images':1}).json() for chapter in chapters]
    monkeypatch.setattr(worker,'ROOT',tmp_path);monkeypatch.setattr(api,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'duration',lambda path:4.0 if Path(path).name.startswith('scene-') else 1.0)
    calls={'voice':0,'image':0};guard=threading.Lock()
    def speech(text,voice,path,*args):
        with guard: calls['voice']+=1
        time.sleep(.03);Path(path).write_bytes(b'speech')
    monkeypatch.setattr(worker.media,'speech',speech)
    class FakeImage:
        def generate(self,prompt,output,check,**kwargs):
            with guard: calls['image']+=1
            time.sleep(.03);Image.new('RGB',(16,16),'blue').save(output,format='PNG')
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'simulated media'))
    owners=['a'*32,'b'*32];claimed=[worker.claim(owner) for owner in owners]
    assert claimed==[job['id'] for job in jobs]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(worker.execute,job_id,owner) for job_id,owner in zip(claimed,owners)]
        for future in futures: future.result()
    assert calls=={'voice':1,'image':1}
    for job in jobs:
        assert client.get(f"/api/jobs/{job['id']}").json()['status']=='completed'
        assert (tmp_path/'episodes'/str(job['id'])/'episode.mp4').exists()
        assert (tmp_path/'episodes'/str(job['id'])/'timeline.json').exists()
        assert not (tmp_path/'episodes'/str(job['id'])/'.attempts').exists()


def test_stale_owner_cannot_checkpoint_or_overwrite_new_owner(client):
    from backend.jobs import worker
    from backend.database.db import Session
    from backend.models import Job
    novel=client.post('/api/novels',json={'title':'Lease fence'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";client.post(base+'/analyze')
    job=client.post(base+'/jobs',json={'max_images':1}).json();assert worker.claim('old')==job['id']
    with Session() as db:
        row=db.get(Job,job['id']);row.lease_owner='new';db.commit()
    token=worker._active_lease.set('old')
    try:
        with pytest.raises(InterruptedError): worker.checkpoint(job['id'],'wrong',50)
    finally: worker._active_lease.reset(token)
    worker.execute(job['id'],'old')
    with Session() as db:
        row=db.get(Job,job['id']);assert row.status=='running' and row.lease_owner=='new'
        row.status='cancelled';db.commit()


def test_heartbeat_and_recovery_are_owned(client):
    from datetime import datetime, timedelta
    from backend.jobs import worker
    from backend.database.db import Session
    from backend.models import Job
    novel=client.post('/api/novels',json={'title':'Lease heartbeat'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";client.post(base+'/analyze')
    job=client.post(base+'/jobs',json={'max_images':1}).json();assert worker.claim('owner-1')==job['id']
    class Once:
        calls=0
        def wait(self,timeout): self.calls+=1;return self.calls>1
    with Session() as db:
        row=db.get(Job,job['id']);row.lease_heartbeat=datetime(2000,1,1);row.lease_expires=datetime(2000,1,1);db.commit()
    worker.heartbeat(job['id'],'wrong-owner',Once())
    with Session() as db: assert db.get(Job,job['id']).lease_heartbeat==datetime(2000,1,1)
    worker.heartbeat(job['id'],'owner-1',Once())
    with Session() as db:
        row=db.get(Job,job['id']);assert row.lease_heartbeat>datetime(2000,1,1) and row.lease_expires>row.lease_heartbeat
    # Recovery is called only by a supervisor holding the OS lock; expired
    # timestamps alone do not let a second live worker steal work.
    worker.recover_interrupted_jobs()
    with Session() as db:
        row=db.get(Job,job['id']);assert row.status=='queued' and row.lease_owner is None and row.attempt_count==1
    client.post(f"/api/jobs/{job['id']}/cancel")


def test_cancellation_during_recovery_is_not_lost(client):
    from sqlalchemy import event
    from backend.database.db import engine
    from backend.jobs import worker
    novel=client.post('/api/novels',json={'title':'Recovery cancellation race'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";client.post(base+'/analyze')
    job=client.post(base+'/jobs',json={'max_images':1}).json()
    assert worker.claim('recovery-owner')==job['id']
    entered=threading.Event();release=threading.Event();recovery_thread=[None]
    def block_select(conn,cursor,statement,parameters,context,executemany):
        if threading.get_ident()==recovery_thread[0] and 'FROM jobs' in statement and statement.lstrip().upper().startswith('SELECT') and not entered.is_set():
            entered.set()
            assert release.wait(5)
    def recover():
        recovery_thread[0]=threading.get_ident()
        worker.recover_interrupted_jobs()
    event.listen(engine,'before_cursor_execute',block_select)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            recovery=pool.submit(recover)
            assert entered.wait(5)
            cancelling=pool.submit(client.post,f"/api/jobs/{job['id']}/cancel")
            try:
                time.sleep(.1)
                assert not cancelling.done()
            finally: release.set()
            recovery.result(timeout=5)
            assert cancelling.result(timeout=5).status_code==200
    finally:
        release.set()
        event.remove(engine,'before_cursor_execute',block_select)
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='cancelled'


def test_concurrent_retries_queue_a_failed_job_only_once(client):
    from backend.database.db import Session
    from backend.models import Job
    novel=client.post('/api/novels',json={'title':'Concurrent retry'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";client.post(base+'/analyze')
    job=client.post(base+'/jobs',json={'max_images':1}).json()
    with Session() as db:
        db.get(Job,job['id']).status='failed';db.commit()
    barrier=threading.Barrier(2)
    def retry(_):
        barrier.wait(timeout=5)
        return client.post(f"/api/jobs/{job['id']}/retry").status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses=list(pool.map(retry,range(2)))
    assert sorted(statuses)==[200,409]
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='queued'
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code==200


def test_provider_slots_are_shared_across_processes(tmp_path,monkeypatch):
    import os, subprocess, sys
    from backend.jobs import provider_limits
    monkeypatch.setattr(provider_limits,'ROOT',tmp_path)
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'NOVELSTUDIO_CROSSPROCESS_CONCURRENCY':'1'}
    script=("from backend.jobs.provider_limits import provider_slot; import sys; "
            "from pathlib import Path; Path(sys.argv[1]).write_text('started'); "
            "slot=provider_slot('crossprocess'); slot.__enter__(); "
            "Path(sys.argv[2]).write_text('acquired'); slot.__exit__(None,None,None)")
    started=tmp_path/'started';acquired=tmp_path/'acquired'
    with provider_slot('crossprocess'):
        child=subprocess.Popen([sys.executable,'-c',script,str(started),str(acquired)],env=env)
        try:
            deadline=time.monotonic()+5
            while not started.exists() and time.monotonic()<deadline and child.poll() is None: time.sleep(.02)
            assert started.exists() and not acquired.exists()
        finally:
            if child.poll() is not None: child.wait()
    child.wait(timeout=5)
    assert child.returncode==0 and acquired.exists()


def test_provider_minimum_start_interval(monkeypatch,tmp_path):
    from backend.jobs import provider_limits
    monkeypatch.setattr(provider_limits,'ROOT',tmp_path)
    monkeypatch.setenv('NOVELSTUDIO_SPACING_CONCURRENCY','2')
    monkeypatch.setenv('NOVELSTUDIO_SPACING_INTERVAL_SECONDS','0.05')
    timestamps=[];barrier=threading.Barrier(2)
    def work(_):
        barrier.wait()
        with provider_slot('spacing'): timestamps.append(time.monotonic())
    with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(work,range(2)))
    assert abs(timestamps[1]-timestamps[0]) >= .04


def test_supervisor_runs_configured_number_of_jobs_concurrently(monkeypatch,tmp_path):
    from backend.jobs import worker
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    monkeypatch.setenv('NOVELSTUDIO_WORKER_CONCURRENCY','2')
    monkeypatch.setattr(worker,'recover_interrupted_jobs',lambda:None)
    ids=iter([1,2,None]);calls=[];barrier=threading.Barrier(2);completed=threading.Event()
    def fake_claim(owner):
        try:return next(ids)
        except StopIteration:return None
    def fake_execute(job_id,owner):
        calls.append((job_id,owner));barrier.wait(timeout=3);completed.set()
    class StopSupervisor(Exception):pass
    def promote():
        if completed.is_set(): raise StopSupervisor()
    monkeypatch.setattr(worker,'claim',fake_claim)
    monkeypatch.setattr(worker,'claim_reference',lambda:None)
    monkeypatch.setattr(worker,'execute',fake_execute)
    monkeypatch.setattr(worker,'promote_due_jobs',promote)
    with pytest.raises(StopSupervisor):worker.main()
    assert {job_id for job_id,_ in calls}=={1,2} and calls[0][1]!=calls[1][1]
