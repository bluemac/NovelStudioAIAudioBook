"""Job inputs are copied and verified before simulated generation starts."""
import io
from pathlib import Path

import pytest
from PIL import Image
from backend.services.asset_copies import copy_snapshot_paths
from backend.services.image_integrity import snapshot_image_hashes, verify_image_hashes


def test_asset_copy_preserves_approved_bytes_and_limits_inputs(tmp_path, monkeypatch):
    root=tmp_path/'storage';root.mkdir();source=root/'original.png';source.write_bytes(b'approved')
    paths={'1':'original.png','2':'original.png'};hashes=snapshot_image_hashes(root,paths)
    copies=copy_snapshot_paths(root,root/'inputs',paths)
    assert copies['1']==copies['2']
    source.write_bytes(b'changed')
    verify_image_hashes(root,copies,hashes)
    assert (root/copies['1']).read_bytes()==b'approved'
    monkeypatch.setattr('backend.services.asset_copies.MAX_INPUT_BYTES',3)
    with pytest.raises(ValueError,match='50 MB'):
        copy_snapshot_paths(root,root/'large',paths)
    with pytest.raises(ValueError,match='unavailable'):
        copy_snapshot_paths(root,root/'escape',{'1':'../outside'})


def test_worker_uses_copied_images_and_music_after_original_changes(client, monkeypatch, tmp_path):
    from backend.api import main
    from backend.database.db import Session
    from backend.jobs import worker
    from backend.models import Novel
    from backend.services import images
    monkeypatch.setattr(main,'ROOT',tmp_path);monkeypatch.setattr(worker,'ROOT',tmp_path);monkeypatch.setattr(images,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Snapshot isolation'}).json();base=f"/api/novels/{novel['id']}"
    source=io.BytesIO();Image.new('RGB',(64,64),'purple').save(source,format='PNG')
    image=client.post(base+'/images',data={'name':'Scene'},files={'file':('scene.png',source.getvalue(),'image/png')}).json()
    music=tmp_path/'music.wav';music.write_bytes(b'original music')
    with Session() as db: db.get(Novel,novel['id']).music_path='music.wav';db.commit()
    chapter=client.post(base+'/chapters',json={'number':1,'title':'One','text':'A star fell.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json();plan['scenes'][0]['image_asset_id']=image['id']
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    queued=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview','max_images':0})
    assert queued.status_code==202,queued.text
    job=queued.json()
    def speech(text,voice,path,*args):
        (tmp_path/image['path']).write_bytes(b'changed image');music.write_bytes(b'changed music')
        Path(path).write_bytes(b'simulated speech')
    monkeypatch.setattr(worker.media,'speech',speech)
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    seen=[]
    def render(args):
        for index,arg in enumerate(args[:-1]):
            if arg=='-i':
                path=Path(args[index+1])
                if 'inputs-' in str(path) and path.is_file(): seen.append((path.suffix,path.read_bytes()))
        Path(args[-1]).write_bytes(b'simulated media')
    monkeypatch.setattr(worker,'run',render)
    assert worker.claim()==job['id'];worker.execute(job['id'])
    state=client.get(f"/api/jobs/{job['id']}").json();assert state['status']=='completed',state['error']
    assert ('.png',source.getvalue()) in seen and ('.wav',b'original music') in seen
    assert not list((tmp_path/'cache').glob(f"job-{job['id']}-inputs-*"))


def test_cleanup_removes_only_marked_abandoned_input_directories(tmp_path):
    from backend.jobs.worker import INPUT_COPY_MARKER, cleanup_abandoned_input_copies
    cache=tmp_path/'cache';cache.mkdir()
    abandoned=cache/'job-8-inputs-12345678';abandoned.mkdir();(abandoned/INPUT_COPY_MARKER).touch();(abandoned/'input').write_bytes(b'data')
    unmarked=cache/'job-9-inputs-12345678';unmarked.mkdir();(unmarked/'user-data').write_bytes(b'keep')
    unrelated=cache/'important-data';unrelated.mkdir();(unrelated/INPUT_COPY_MARKER).touch()
    outside=tmp_path/'outside';outside.mkdir();(outside/INPUT_COPY_MARKER).touch()
    link=cache/'job-10-inputs-12345678'
    try: link.symlink_to(outside, target_is_directory=True)
    except OSError: link=None
    cleanup_abandoned_input_copies(tmp_path)
    assert not abandoned.exists()
    assert (unmarked/'user-data').read_bytes()==b'keep' and unrelated.exists() and outside.exists()
    if link is not None: assert link.is_symlink()
