"""Manual two-layer parallax tests; FFmpeg and voice synthesis are simulated."""
import io
import json
from copy import deepcopy
from pathlib import Path
from PIL import Image

from backend.services.animation import masked_parallax_graph


def test_parallax_graph_combines_mask_particles_and_lighting():
    graph=masked_parallax_graph('pan left',1280,720,4.0,'fade',True,True)
    assert '[fg][mask]alphamerge[front]' in graph
    assert '[base][front]overlay=' in graph
    assert '[2:v]scale=1280:720' in graph
    assert 'eq=brightness=' in graph and 'fade=t=in' in graph
    assert graph.endswith('format=yuv420p[v]')


def test_manual_parallax_ownership_validation_and_simulated_render(client,monkeypatch,tmp_path):
    from backend.api import main
    from backend.jobs import worker
    from backend.services import images as image_service
    for module in (main,worker,image_service): monkeypatch.setattr(module,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'duration',lambda path:5.0 if Path(path).name.startswith('scene-') else 1.0)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'fake audio'))
    monkeypatch.setattr(worker.media,'particle_overlay',lambda path:Path(path).write_bytes(b'fake particles'))
    commands=[]
    def fake_run(args): commands.append(args);Path(args[-1]).write_bytes(b'fake media')
    monkeypatch.setattr(worker,'run',fake_run)
    def upload(novel_id,name,size,color):
        stream=io.BytesIO();Image.new('RGB',size,color).save(stream,format='PNG')
        response=client.post(f'/api/novels/{novel_id}/images',data={'name':name},files={'file':('image.png',stream.getvalue(),'image/png')})
        assert response.status_code==201,response.text
        return response.json()['id']
    novel=client.post('/api/novels',json={'title':'Manual parallax'}).json()
    foreign=client.post('/api/novels',json={'title':'Other novel'}).json()
    base=upload(novel['id'],'Scene',(32,32),'red')
    mask=upload(novel['id'],'Mask',(32,32),'white')
    wrong_size=upload(novel['id'],'Wrong size',(16,32),'white')
    foreign_mask=upload(foreign['id'],'Foreign mask',(32,32),'white')
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'A star fell.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    scene=plan['scenes'][0];scene['image_asset_id']=base;scene['parallax_mask_asset_id']=foreign_mask
    invalid=deepcopy(plan);invalid['scenes'][0]['image_asset_id']=None
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=invalid).status_code==422
    invalid=deepcopy(plan);invalid['scenes'][0]['visual_cuts']=[{'offset':1,'image_asset_id':base}]
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=invalid).status_code==422
    revision=client.get(f"/api/chapters/{chapter['id']}/plan-revisions").json()['current_revision']
    save=f"/api/chapters/{chapter['id']}/plan-revisions"
    assert client.put(save,json={'expected_revision':revision,'plan':plan}).status_code==400
    scene['parallax_mask_asset_id']=wrong_size
    saved=client.put(save,json={'expected_revision':revision,'plan':plan});assert saved.status_code==200,saved.text
    response=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'})
    assert response.status_code==400 and 'same pixel dimensions' in response.text
    scene['parallax_mask_asset_id']=mask;scene['visual_effects']=['particles','animated_lighting']
    revision=saved.json()['current_revision']
    saved=client.put(save,json={'expected_revision':revision,'plan':plan});assert saved.status_code==200,saved.text
    for version in (2,3):
        url=f"/api/chapters/{chapter['id']}/timeline-v{version}"
        document=client.get(url).json()
        roundtrip=client.put(url,json=document)
        assert roundtrip.status_code==200,roundtrip.text
        assert roundtrip.json()['plan']['scenes'][0]['parallax_mask_asset_id']==mask
    restricted=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview','animation_mode':'cinematic'})
    assert restricted.status_code==400 and 'only in Economy mode' in restricted.text
    revision=client.get(f"/api/chapters/{chapter['id']}/plan-revisions").json()['current_revision']
    estimate=client.post(f"/api/chapters/{chapter['id']}/animation-estimate",json={'mode':'cinematic','expected_plan_revision':revision})
    assert estimate.status_code==400 and 'only in Economy mode' in estimate.text
    invalid_index=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview','regenerate_images':[-100]})
    assert invalid_index.status_code==422
    assert client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview','regenerate_images':[0]}).status_code==400
    queued=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview','max_images':0})
    assert queued.status_code==202,queued.text
    job_id=queued.json()['id'];assert worker.claim()==job_id;worker.execute(job_id)
    state=client.get(f'/api/jobs/{job_id}').json();assert state['status']=='completed',state['error']
    graph_commands=[args for args in commands if '-filter_complex' in args and 'alphamerge' in args[args.index('-filter_complex')+1]]
    assert len(graph_commands)==1 and '3:a' in graph_commands[0]
    timeline=json.loads((tmp_path/'episodes'/str(job_id)/'timeline.json').read_text())
    assert timeline['scenes'][0]['parallax_mask_asset_id']==mask
    # Even same-size file changes are detected before constructing the graph.
    queued=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview','max_images':0})
    assert queued.status_code==202,queued.text
    from backend.database.db import Session
    from backend.models import ImageAsset
    with Session() as db: mask_path=tmp_path/db.get(ImageAsset,mask).path
    Image.new('RGB',(32,32),'black').save(mask_path,format='PNG')
    second_id=queued.json()['id'];assert worker.claim()==second_id;worker.execute(second_id)
    second=client.get(f'/api/jobs/{second_id}').json()
    assert second['status']=='failed' and 'changed since this job was queued' in second['error']
