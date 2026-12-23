import json

import pytest

from backend.database.db import Session
from backend.models import Job


def completed_episode(client, monkeypatch, tmp_path):
    from backend.api import main
    monkeypatch.setattr(main, 'ROOT', tmp_path)
    novel=client.post('/api/novels',json={'title':'Output safety'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A lantern glowed.'}).json()
    base=f"/api/chapters/{chapter['id']}"
    assert client.post(base+'/analyze').status_code==200
    job=client.post(base+'/jobs',json={'resolution':'preview'}).json()
    with Session() as db:
        db.get(Job,job['id']).status='completed'
        db.commit()
    folder=tmp_path/'episodes'/str(job['id']);folder.mkdir(parents=True)
    return job['id'],folder


def test_episode_output_rejects_symlinks(client,monkeypatch,tmp_path):
    job_id,folder=completed_episode(client,monkeypatch,tmp_path)
    outside=tmp_path/'private';outside.write_text('private-content')
    try:
        for name in ('episode.mp4','scene-0000.mp4','timeline.json'):
            (folder/name).symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip('Symlinks are unavailable on this platform')
    base=f'/api/jobs/{job_id}'
    assert client.get(base+'/files/mp4').status_code==404
    assert client.get(base+'/timeline').status_code==404
    assert client.get(base+'/scenes').json()[0]['available'] is False
    assert client.get(base+'/scenes/0/preview').status_code==404


def test_episode_timing_read_is_bounded_and_handles_bad_encoding(client,monkeypatch,tmp_path):
    job_id,folder=completed_episode(client,monkeypatch,tmp_path)
    path=folder/'timeline.json';url=f'/api/jobs/{job_id}/timeline'
    path.write_bytes(b'\xff')
    assert client.get(url).status_code==500
    path.write_bytes(b' '* (10*1024*1024+1))
    assert client.get(url).status_code==500
    path.write_text(json.dumps({'duration':1,'scenes':[]}))
    assert client.get(url).json()=={'duration':1,'scenes':[]}


def test_episode_output_rejects_symlinked_job_directory(client,monkeypatch,tmp_path):
    job_id,folder=completed_episode(client,monkeypatch,tmp_path)
    folder.rmdir()
    outside=tmp_path/'other';outside.mkdir();(outside/'episode.mp4').write_bytes(b'private')
    try: folder.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError): pytest.skip('Symlinks are unavailable on this platform')
    assert client.get(f'/api/jobs/{job_id}/files/mp4').status_code==404
