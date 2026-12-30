"""Preview only stored artwork; tests use synthetic bytes, never rendering."""
import hashlib
import json
from backend.database.db import ROOT, Session
from backend.models import Job


def test_scene_artwork_preview_checks_completed_job_and_cache_integrity(client):
    novel=client.post('/api/novels',json={'title':'Artwork preview fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A tree stands.'}).json()
    with Session() as db:
        job=Job(chapter_id=chapter['id'],status='completed');db.add(job);db.commit();job_id=job.id
    key='e'*64;content=b'synthetic image bytes';cache=ROOT/'cache';cache.mkdir(exist_ok=True)
    image=cache/(key+'.png');image.write_bytes(content)
    image.with_name(image.name+'.sha256').write_text(hashlib.sha256(content).hexdigest()+'\n',encoding='ascii')
    folder=ROOT/'episodes'/str(job_id);folder.mkdir(parents=True,exist_ok=True)
    (folder/'timeline.json').write_text(json.dumps({'scenes':[{'image_provenance':{'source':'generated','cache_key':key}}]}))
    path=f'/api/jobs/{job_id}/scenes/0/artwork'
    assert client.get(path).content==content
    image.write_bytes(b'changed');assert client.get(path).status_code==409
    with Session() as db:
        current=db.get(Job,job_id);current.status='failed';db.commit()
    assert client.get(path).status_code==409


def test_existing_artwork_can_be_promoted_without_generation(client):
    import io
    from PIL import Image
    novel=client.post('/api/novels',json={'title':'Reuse artwork fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A tree stands.'}).json()
    with Session() as db:
        job=Job(chapter_id=chapter['id'],status='completed');db.add(job);db.commit();job_id=job.id
    image=io.BytesIO();Image.new('RGB',(64,64),'green').save(image,format='PNG');content=image.getvalue()
    key='f'*64;cache=ROOT/'cache';cache.mkdir(exist_ok=True);source=cache/(key+'.png');source.write_bytes(content)
    source.with_name(source.name+'.sha256').write_text(hashlib.sha256(content).hexdigest()+'\n',encoding='ascii')
    folder=ROOT/'episodes'/str(job_id);folder.mkdir(parents=True,exist_ok=True)
    (folder/'timeline.json').write_text(json.dumps({'scenes':[{'image_provenance':{'source':'generated','cache_key':key}}]}))
    path=f'/api/jobs/{job_id}/scenes/0/artwork/promote'
    first=client.post(path);second=client.post(path)
    assert first.status_code==200 and second.status_code==200
    assert first.json()['asset_id']==second.json()['asset_id']
    assert client.get(f"/api/images/{first.json()['asset_id']}/file").content==content
