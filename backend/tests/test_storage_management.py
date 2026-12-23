from pathlib import Path
import pytest
from backend.database.db import Session
from backend.models import Job


def test_storage_counts_ignore_symlinks(tmp_path):
    from backend.services.storage import measure
    (tmp_path/'cache').mkdir();(tmp_path/'cache'/'a.wav').write_bytes(b'123')
    outside=tmp_path.parent/'novelstudio-outside-test';outside.mkdir(exist_ok=True);(outside/'secret').write_text('no')
    (tmp_path/'cache'/'link').symlink_to(outside,target_is_directory=True)
    result=measure(tmp_path)
    assert result['categories']['cache']['bytes']==3 and result['categories']['cache']['files']==1


def test_archive_only_finished_job_and_preserve_other_outputs(client,monkeypatch,tmp_path):
    from backend.api import main as api
    monkeypatch.setattr(api,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Storage history'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";client.post(base+'/analyze')
    job=client.post(base+'/jobs',json={'max_images':1}).json();url=f"/api/jobs/{job['id']}"
    path=tmp_path/'episodes'/str(job['id']);path.mkdir(parents=True);(path/'episode.mp4').write_bytes(b'episode')
    other=tmp_path/'episodes'/'999999';other.mkdir();(other/'episode.mp4').write_bytes(b'keep')
    assert client.delete(url+'/output').status_code==409 and path.exists()
    assert client.post(url+'/cancel').status_code==200
    with Session() as db:
        row=db.get(Job,job['id']);row.status='completed';row.output=f'episodes/{job["id"]}/episode.mp4';db.commit()
    assert client.get('/api/storage').json()['categories']['episodes']['files']==2
    assert client.delete(url+'/output').json()['status']=='archived'
    assert not path.exists() and (other/'episode.mp4').read_bytes()==b'keep'
    assert client.get(url).json()['status']=='archived'
    assert client.delete(url+'/output').status_code==200
    assert client.post(url+'/retry').status_code==409


def test_archive_refuses_symlink_outside_storage(client,monkeypatch,tmp_path):
    from backend.api import main as api
    monkeypatch.setattr(api,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Storage symlink'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";client.post(base+'/analyze')
    job=client.post(base+'/jobs',json={'max_images':1}).json();url=f"/api/jobs/{job['id']}";client.post(url+'/cancel')
    outside=tmp_path.parent/'novelstudio-keep-test';outside.mkdir(exist_ok=True)
    (tmp_path/'episodes').mkdir();(tmp_path/'episodes'/str(job['id'])).symlink_to(outside,target_is_directory=True)
    assert client.delete(url+'/output').status_code==400
    assert outside.exists()


def test_archive_refuses_symlinked_episodes_directory_inside_storage(client,monkeypatch,tmp_path):
    from backend.api import main as api
    monkeypatch.setattr(api,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Storage root link'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";client.post(base+'/analyze')
    job=client.post(base+'/jobs',json={'max_images':1}).json();url=f"/api/jobs/{job['id']}"
    assert client.post(url+'/cancel').status_code==200
    other=tmp_path/'other'/str(job['id']);other.mkdir(parents=True);(other/'keep').write_text('important')
    try: (tmp_path/'episodes').symlink_to(tmp_path/'other',target_is_directory=True)
    except (OSError,NotImplementedError): pytest.skip('Symlinks are unavailable on this platform')
    assert client.delete(url+'/output').status_code==400
    assert (other/'keep').read_text()=='important'
    assert client.get(url).json()['status']=='cancelled'


def test_worker_refuses_symlinked_episode_root_before_render(client,monkeypatch,tmp_path):
    from backend.api import main as api
    from backend.jobs import worker
    monkeypatch.setattr(api,'ROOT',tmp_path);monkeypatch.setattr(worker,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Unsafe render root'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";client.post(base+'/analyze')
    job=client.post(base+'/jobs',json={'max_images':1}).json()
    other=tmp_path/'other';other.mkdir();(other/'keep').write_text('important')
    try: (tmp_path/'episodes').symlink_to(other,target_is_directory=True)
    except (OSError,NotImplementedError): pytest.skip('Symlinks are unavailable on this platform')
    assert worker.claim()==job['id']
    worker.execute(job['id'])
    result=client.get(f"/api/jobs/{job['id']}").json()
    assert result['status']=='failed' and 'output directory' in result['error']
    assert (other/'keep').read_text()=='important' and len(list(other.iterdir()))==1
