from pathlib import Path
from unittest.mock import patch
import pytest
from backend.jobs.single_worker import exclusive_worker, WorkerAlreadyRunning


def test_second_worker_cannot_recover_while_first_holds_lock(tmp_path):
    with exclusive_worker(tmp_path):
        with pytest.raises(WorkerAlreadyRunning):
            with exclusive_worker(tmp_path): pass
    with exclusive_worker(tmp_path): pass


def test_worker_never_recovers_when_lock_is_held(tmp_path,monkeypatch):
    from backend.jobs import worker
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    with exclusive_worker(tmp_path), patch.object(worker,'recover_interrupted_jobs') as recover, patch.object(worker,'cleanup_abandoned_input_copies') as cleanup, patch.object(worker,'cleanup_abandoned_render_attempts') as cleanup_renders:
        with pytest.raises(WorkerAlreadyRunning): worker.main()
        recover.assert_not_called()
        cleanup.assert_not_called()
        cleanup_renders.assert_not_called()


def test_late_failure_does_not_overwrite_completed_job(client,monkeypatch):
    from backend.jobs import worker
    from backend.database.db import Session
    from backend.models import Job
    novel=client.post('/api/novels',json={'title':'Late failure'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    response=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'max_images':1})
    job_id=response.json()['id'];assert worker.claim()==job_id
    def late_error(id):
        with Session() as db:
            job=db.get(Job,id);job.status='completed';job.stage='Complete';db.commit()
        raise RuntimeError('late error')
    monkeypatch.setattr(worker,'produce',late_error);worker.execute(job_id)
    state=client.get(f'/api/jobs/{job_id}').json()
    assert state['status']=='completed' and state['stage']=='Complete'


def test_failure_during_pending_cancellation_is_cancelled(client,monkeypatch):
    from backend.jobs import worker
    from backend.database.db import Session
    from backend.models import Job
    novel=client.post('/api/novels',json={'title':'Cancel race'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'max_images':1}).json()
    assert worker.claim()==job['id']
    def interrupted(id):
        with Session() as db:
            item=db.get(Job,id);item.cancel_requested=1;db.commit()
        raise RuntimeError('provider stopped')
    monkeypatch.setattr(worker,'produce',interrupted);worker.execute(job['id'])
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='cancelled'


def test_process_exit_releases_worker_lock(tmp_path):
    import subprocess, sys, time
    marker=tmp_path/'ready'
    script=("import sys,time; from pathlib import Path; "
            "from backend.jobs.single_worker import exclusive_worker; "
            "root=Path(sys.argv[1]); lock=exclusive_worker(root); lock.__enter__(); "
            "(root/'ready').write_text('ready'); time.sleep(30)")
    child=subprocess.Popen([sys.executable,'-c',script,str(tmp_path)])
    try:
        deadline=time.monotonic()+10
        while not marker.exists() and time.monotonic()<deadline and child.poll() is None:
            time.sleep(.05)
        assert marker.exists(), 'child worker did not acquire lock'
        with pytest.raises(WorkerAlreadyRunning):
            with exclusive_worker(tmp_path): pass
    finally:
        child.terminate();child.wait(timeout=5)
    with exclusive_worker(tmp_path): pass


def test_abandoned_render_cleanup_preserves_unmarked_and_symlinked_content(tmp_path):
    from backend.jobs import worker
    attempts=tmp_path/'episodes'/'17'/'.attempts';attempts.mkdir(parents=True)
    marked=attempts/('a'*32);marked.mkdir();(marked/worker.ATTEMPT_MARKER).touch();(marked/'temporary').write_text('render')
    unmarked=attempts/('b'*32);unmarked.mkdir();(unmarked/'keep').write_text('user data')
    wrong_name=attempts/'user-directory';wrong_name.mkdir();(wrong_name/worker.ATTEMPT_MARKER).touch()
    external=tmp_path/'external';external.mkdir();(external/worker.ATTEMPT_MARKER).touch();(external/'keep').touch()
    try: (attempts/('c'*32)).symlink_to(external, target_is_directory=True)
    except (OSError, NotImplementedError): pass
    worker.cleanup_abandoned_render_attempts(tmp_path)
    assert not marked.exists()
    assert (unmarked/'keep').read_text()=='user data'
    assert wrong_name.exists() and (external/'keep').exists()


def test_failed_render_removes_its_marked_attempt(monkeypatch,tmp_path):
    from backend.jobs import worker
    owner='d'*32;job_id=999999
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    attempt=tmp_path/'episodes'/str(job_id)/'.attempts'/owner
    def fail(_):
        attempt.mkdir(parents=True)
        (attempt/worker.ATTEMPT_MARKER).touch()
        (attempt/'partial.mp4').write_bytes(b'partial')
        raise RuntimeError('simulated failure')
    monkeypatch.setattr(worker,'produce',fail)
    worker.execute(job_id,owner)
    assert not attempt.exists()
