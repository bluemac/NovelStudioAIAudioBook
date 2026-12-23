from pathlib import Path
import pytest
from backend.services.cache_integrity import ensure_image_cache_integrity


def test_image_cache_adopts_existing_entry_and_detects_later_modification(tmp_path):
    image=tmp_path/'image.png';image.write_bytes(b'original')
    ensure_image_cache_integrity(image)
    sidecar=tmp_path/'image.png.sha256'
    assert len(sidecar.read_text())==65
    ensure_image_cache_integrity(image)
    image.write_bytes(b'corrupted')
    with pytest.raises(ValueError,match='select this scene for image regeneration'):
        ensure_image_cache_integrity(image)
    assert image.read_bytes()==b'corrupted'
    sidecar.write_text('not-a-digest')
    with pytest.raises(ValueError,match='Cached image changed'):
        ensure_image_cache_integrity(image)


def test_image_cache_check_preserves_cancellation(tmp_path):
    image=tmp_path/'large.png';image.write_bytes(b'x' * (2 * 1024 * 1024))
    def cancel(): raise InterruptedError('Cancelled by user')
    with pytest.raises(InterruptedError): ensure_image_cache_integrity(image,cancel)
    assert not Path(str(image)+'.sha256').exists()


@pytest.mark.parametrize('damage', ['changed', 'missing'])
def test_damaged_image_cache_requires_explicit_regeneration(client, monkeypatch, tmp_path, damage):
    from backend.jobs import worker
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Cache recovery'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A star fell.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json();scene_id=plan['scenes'][0]['timeline_id']
    calls=[]
    class FakeImage:
        def generate(self,prompt,output,check,**kwargs): calls.append(True);output.write_bytes(b'generated image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'speech'))
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'simulated media'))
    url=f"/api/chapters/{chapter['id']}/jobs"
    def produce(options):
        response=client.post(url,json={'resolution':'preview','max_images':1,**options});assert response.status_code==202,response.text
        job_id=response.json()['id'];assert worker.claim()==job_id;worker.execute(job_id)
        return client.get(f'/api/jobs/{job_id}').json()
    assert produce({})['status']=='completed'
    sidecar=next((tmp_path/'cache').glob('*.png.sha256'))
    image=Path(str(sidecar)[:-7])
    if damage=='missing': image.unlink()
    else: image.write_bytes(b'damaged')
    failed=produce({});assert failed['status']=='failed' and 'image regeneration' in failed['error']
    assert len(calls)==1
    assert produce({'regenerate_image_scene_ids':[scene_id]})['status']=='completed'
    assert len(calls)==2


def test_damaged_speech_cache_requires_explicit_regeneration(client, monkeypatch, tmp_path):
    from backend.jobs import worker
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Speech cache recovery'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A star fell.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json();segment_id=plan['scenes'][0]['segments'][0]['id']
    calls=[]
    def speech(text,voice,path,*args): calls.append(True);Path(path).write_bytes(b'generated speech')
    monkeypatch.setattr(worker.media,'speech',speech)
    class FakeImage:
        def generate(self,prompt,output,check,**kwargs): output.write_bytes(b'image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'simulated media'))
    url=f"/api/chapters/{chapter['id']}/jobs"
    def produce(options):
        response=client.post(url,json={'resolution':'preview','max_images':1,**options});assert response.status_code==202,response.text
        job_id=response.json()['id'];assert worker.claim()==job_id;worker.execute(job_id)
        return client.get(f'/api/jobs/{job_id}').json()
    assert produce({})['status']=='completed'
    sidecar=next((tmp_path/'cache').glob('*.wav.sha256'))
    Path(str(sidecar)[:-7]).write_bytes(b'damaged')
    failed=produce({});assert failed['status']=='failed' and 'speech regeneration' in failed['error']
    assert len(calls)==1
    assert produce({'regenerate_speech_ids':[segment_id]})['status']=='completed'
    assert len(calls)==2
