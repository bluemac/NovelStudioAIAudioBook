import hashlib
import io
import json
import re

import httpx
import pytest
from PIL import Image

from backend.database.db import ROOT, Session
from backend.models import Job
from backend.providers.image import ComfyUIImageProvider, ImageSettings


def png(colour):
    data=io.BytesIO(); Image.new('RGB',(64,64),colour).save(data,format='PNG'); return data.getvalue()


def test_comfy_reference_workflow_uses_uploaded_image_without_network(monkeypatch, tmp_path):
    original = httpx.Client
    received=[]
    def handler(request):
        received.append(request.url.path)
        if request.url.path == '/upload/image':
            match=re.search(rb'filename="(novelstudio-[0-9a-f]{64}\.png)"',request.content)
            assert match and png('red') in request.content
            return httpx.Response(200,json={'name':match.group(1).decode(),'subfolder':'','type':'input'})
        if request.url.path == '/prompt':
            workflow=json.loads(request.content)['prompt']
            assert workflow['8']['class_type']=='LoadImage'
            assert workflow['9']['class_type']=='ImageScale'
            assert workflow['10']['class_type']=='VAEEncode'
            assert workflow['5']['inputs']['latent_image']==['10',0]
            assert workflow['5']['inputs']['denoise']==0.55
            return httpx.Response(200,json={'prompt_id':'mock-job'})
        if request.url.path == '/history/mock-job':
            return httpx.Response(200,json={'mock-job':{'status':{'completed':True},'outputs':{'7':{'images':[{'filename':'out.png','type':'output'}]}}}})
        if request.url.path == '/view':
            assert request.headers['accept-encoding']=='identity'
            return httpx.Response(200,content=png('blue'))
        raise AssertionError(request.url.path)
    monkeypatch.setattr('backend.providers.image.httpx.Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    reference=tmp_path/'reference.png'; reference.write_bytes(png('red'))
    output=tmp_path/'output.png'
    settings=ImageSettings(provider='comfyui',url='http://localhost:8188',checkpoint='model.safetensors')
    ComfyUIImageProvider(settings).generate('A lantern',output,lambda: None,reference=reference)
    assert received==['/upload/image','/prompt','/history/mock-job','/view']
    assert output.is_file()
    assert settings.cache_key('A lantern','1:abc') != settings.cache_key('A lantern','2:abc')
    assert settings.cache_key('A lantern','1:abc') != settings.cache_key('A lantern','1:def')


def test_comfy_rejects_oversized_reference_before_submission(monkeypatch,tmp_path):
    from backend.providers import image as provider_module
    monkeypatch.setattr(provider_module,'MAX_IMAGE_BYTES',64)
    original=httpx.Client
    def reject(request): pytest.fail('No request should be submitted for an oversized reference')
    monkeypatch.setattr(provider_module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(reject),**kwargs))
    reference=tmp_path/'large.png';reference.write_bytes(b'x'*65)
    settings=ImageSettings(provider='comfyui',url='http://localhost:8188',checkpoint='model.safetensors')
    with pytest.raises(RuntimeError,match='too large'):
        ComfyUIImageProvider(settings).generate('A lantern',tmp_path/'output.png',lambda:None,reference=reference)


def test_queue_snapshots_only_approved_references_for_own_chapter(client,monkeypatch):
    monkeypatch.setenv('IMAGE_PROVIDER','comfyui')
    monkeypatch.setenv('COMFYUI_CHECKPOINT','test.safetensors')
    novel=client.post('/api/novels',json={'title':'Conditioning'}).json()
    other=client.post('/api/novels',json={'title':'Other conditioning'}).json()
    def chapter(novel_id,number):
        c=client.post(f'/api/novels/{novel_id}/chapters',json={'number':number,'title':'One','text':'“Go,” Mira said.'}).json()
        client.post(f"/api/chapters/{c['id']}/analyze")
        return c
    early=chapter(novel['id'],1); later=chapter(novel['id'],2); foreign_chapter=chapter(other['id'],1)
    def reference(novel_id, approved, start):
        character=client.get(f'/api/novels/{novel_id}/characters').json()[0]
        image=client.post(f'/api/novels/{novel_id}/images',data={'name':'Reference'},files={'file':('ref.png',png('red'),'image/png')}).json()
        item=client.post(f"/api/characters/{character['id']}/references",json={'image_asset_id':image['id'],'approved':approved,'start_chapter':start}).json()
        return item, image, character
    ref,image,character=reference(novel['id'],True,2)
    unbounded_image=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Unbounded'},files={'file':('other.png',png('green'),'image/png')}).json()
    unbounded=client.post(f"/api/characters/{character['id']}/references",json={'image_asset_id':unbounded_image['id'],'approved':True}).json()
    assert all(item['id']!=unbounded['id'] for item in client.get(f"/api/chapters/{later['id']}/available-references").json())
    foreign,_,_=reference(other['id'],True,1)
    assert client.get(f"/api/chapters/{early['id']}/available-references").json()==[]
    assert client.get(f"/api/chapters/{later['id']}/available-references").json()[0]['id']==ref['id']
    def choose(c,reference_id):
        p=client.get(f"/api/chapters/{c['id']}/plan-revisions").json()['plan']; p['scenes'][0]['reference_item_id']=reference_id
        assert client.put(f"/api/chapters/{c['id']}/plan",json=p).status_code==200
    choose(early,ref['id'])
    assert client.post(f"/api/chapters/{early['id']}/jobs",json={}).status_code==400
    choose(later,foreign['id'])
    assert client.post(f"/api/chapters/{later['id']}/jobs",json={}).status_code==400
    choose(later,ref['id'])
    reference_url=f"/api/characters/{character['id']}/references/{ref['id']}"
    assert client.put(reference_url,json={'image_asset_id':image['id'],'approved':False,'start_chapter':2}).status_code==200
    assert client.post(f"/api/chapters/{later['id']}/jobs",json={}).status_code==400
    assert client.put(reference_url,json={'image_asset_id':image['id'],'approved':True,'start_chapter':1,'end_chapter':1}).status_code==200
    assert client.post(f"/api/chapters/{later['id']}/jobs",json={}).status_code==400
    assert client.put(reference_url,json={'image_asset_id':image['id'],'approved':True,'start_chapter':2}).status_code==200
    monkeypatch.setenv('IMAGE_PROVIDER','mock')
    assert client.post(f"/api/chapters/{later['id']}/jobs",json={}).status_code==400
    monkeypatch.setenv('IMAGE_PROVIDER','comfyui')
    result=client.post(f"/api/chapters/{later['id']}/jobs",json={})
    assert result.status_code==202, result.text
    job_id=result.json()['id']
    with Session() as db:
        snapshot=json.loads(db.get(Job,job_id).reference_snapshot)
    saved=next(iter(snapshot.values()))
    assert saved['reference_id']==ref['id'] and saved['character_id']==character['id']
    content=(ROOT / saved['path']).read_bytes()
    assert hashlib.sha256(content).hexdigest()==saved['sha256']
    assert client.delete(f"/api/characters/{character['id']}/references/{ref['id']}").status_code==204
    assert (ROOT / saved['path']).read_bytes()==content
    assert client.post(f'/api/jobs/{job_id}/cancel').status_code==200
    # Revoking approval prevents future jobs; existing queued snapshots remain unchanged.
    assert client.post(f"/api/chapters/{later['id']}/jobs",json={}).status_code==400


def test_worker_retries_with_immutable_reference_snapshot(client,monkeypatch,tmp_path):
    from pathlib import Path
    from backend.jobs import worker
    monkeypatch.setenv('IMAGE_PROVIDER','comfyui'); monkeypatch.setenv('COMFYUI_CHECKPOINT','test.safetensors')
    novel=client.post('/api/novels',json={'title':'Reference retry'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Run,” Kora said.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    image=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Front'},files={'file':('front.png',png('purple'),'image/png')}).json()
    ref=client.post(f"/api/characters/{character['id']}/references",json={'image_asset_id':image['id'],'approved':True,'start_chapter':1}).json()
    plan['scenes'][0]['reference_item_id']=ref['id']
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    response=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview'})
    assert response.status_code==202, response.text
    job_id=response.json()['id']; calls=[]
    # Keep simulated audio and video out of the session-wide test cache.
    with Session() as db:
        saved_snapshot=json.loads(db.get(Job,job_id).reference_snapshot)
    for item in saved_snapshot.values():
        destination=tmp_path / item['path']; destination.parent.mkdir(parents=True,exist_ok=True)
        destination.write_bytes((ROOT / item['path']).read_bytes())
    saved_reference=destination
    original_reference=saved_reference.read_bytes()
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    class SimulatedProvider:
        def generate(self,prompt,output,check_cancel,*,reference):
            calls.append(reference.read_bytes()); check_cancel()
            output.write_bytes(png('blue'))
    monkeypatch.setattr(worker,'image_provider',lambda settings: SimulatedProvider())
    def speech(text,voice,path,*args):
        saved_reference.write_bytes(b'changed after preflight')
        Path(path).write_bytes(b'speech')
    monkeypatch.setattr(worker.media,'speech',speech)
    monkeypatch.setattr(worker,'duration',lambda path: 4.0 if Path(path).name.startswith('scene-') else 1.0)
    render_calls=[]
    def render(args):
        if str(args[-1]).endswith('.mp4') and not render_calls:
            render_calls.append(1);raise RuntimeError('simulated rendering interruption')
        Path(args[-1]).write_bytes(b'simulated media')
    monkeypatch.setattr(worker,'run',render)
    assert worker.claim()==job_id; worker.execute(job_id)
    assert client.get(f'/api/jobs/{job_id}').json()['status']=='failed'
    assert calls==[original_reference]
    cached=next((tmp_path/'cache').glob('*.png'))
    cached.with_suffix('.image.pending').write_text('pending')
    saved_reference.write_bytes(original_reference)
    # The gallery can change, but the existing job keeps the approved bytes and inputs.
    assert client.delete(f"/api/characters/{character['id']}/references/{ref['id']}").status_code==204
    assert client.post(f'/api/jobs/{job_id}/retry').status_code==200
    assert worker.claim()==job_id; worker.execute(job_id)
    assert client.get(f'/api/jobs/{job_id}').json()['status']=='completed'
    assert calls==[original_reference]
    assert not list((tmp_path/'cache').glob('*.image.pending'))
    provenance=client.get(f'/api/jobs/{job_id}/reference-provenance').json()['scenes']
    assert next(iter(provenance.values()))['seed'] > 0
    assert all('path' not in item for item in provenance.values())


def test_capabilities_do_not_claim_live_verification(client,monkeypatch):
    monkeypatch.setenv('IMAGE_PROVIDER','mock')
    result=client.get('/api/providers/capabilities').json()
    assert result['reference_conditioning']['supported'] is False
    assert result['reference_sheet_generation']['mock'] is True
    monkeypatch.setenv('IMAGE_PROVIDER','comfyui')
    result=client.get('/api/providers/capabilities').json()
    assert result['reference_conditioning']=={'supported':True,'workflow':'comfyui-img2img-v1','verification':'simulated-only'}
    monkeypatch.setenv('IMAGE_PROVIDER','runpod')
    assert not client.get('/api/providers/capabilities').json()['reference_sheet_generation']['supported']


def test_corrupted_reference_snapshot_is_repaired_before_reuse(client, monkeypatch):
    """A matching filename must not silently publish a damaged snapshot."""
    monkeypatch.setenv('IMAGE_PROVIDER', 'comfyui')
    monkeypatch.setenv('COMFYUI_CHECKPOINT', 'test.safetensors')
    novel=client.post('/api/novels',json={'title':'Snapshot integrity'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Go,” Rina said.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    original=png('orange')
    image=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Front'},files={'file':('front.png',original,'image/png')}).json()
    reference=client.post(f"/api/characters/{character['id']}/references",json={'image_asset_id':image['id'],'approved':True,'start_chapter':1}).json()
    plan['scenes'][0]['reference_item_id']=reference['id']
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    response=client.post(f"/api/chapters/{chapter['id']}/jobs",json={})
    assert response.status_code==202, response.text
    with Session() as db:
        snapshot=next(iter(json.loads(db.get(Job,response.json()['id']).reference_snapshot).values()))
    target=ROOT / snapshot['path']
    # Replace with a same-size corrupted payload, which a size-only check misses.
    target.write_bytes(b'X' * len(target.read_bytes()))
    assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code==200
    retry=client.post(f"/api/chapters/{chapter['id']}/jobs",json={})
    assert retry.status_code==202, retry.text
    assert hashlib.sha256(target.read_bytes()).hexdigest()==snapshot['sha256']
    assert target.read_bytes()==original
    assert client.post(f"/api/jobs/{retry.json()['id']}/cancel").status_code==200


def test_runpod_paid_job_snapshots_approved_reference(client, monkeypatch):
    from uuid import uuid4
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION', 'true')
    monkeypatch.setenv('IMAGE_PROVIDER', 'runpod')
    monkeypatch.setenv('RUNPOD_ENDPOINT_ID', 'fixture-endpoint')
    monkeypatch.setenv('RUNPOD_CHECKPOINT', 'fixture.safetensors')
    monkeypatch.setenv('RUNPOD_IMAGE_MAX_COST_USD', '0.05')
    monkeypatch.setenv('MONTHLY_BUDGET_USD', '5')
    novel = client.post('/api/novels',json={'title':'RunPod reference'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Run,” Mira said.'}).json()
    plan = client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    character = client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    image = client.post(f"/api/novels/{novel['id']}/images",data={'name':'Front'},files={'file':('front.png',png('red'),'image/png')}).json()
    reference = client.post(f"/api/characters/{character['id']}/references",json={'image_asset_id':image['id'],'approved':True,'start_chapter':1}).json()
    plan['scenes'][0]['reference_item_id'] = reference['id']
    path = f"/api/chapters/{chapter['id']}"
    assert client.put(path+'/plan',json=plan).status_code == 200
    estimate = client.get(path+'/estimate').json()
    response = client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'max_cost':'0.05','paid_confirmed':True,'approved_estimate_token':estimate['estimate_token']})
    assert response.status_code == 202, response.text
    with Session() as db:
        snapshot = next(iter(json.loads(db.get(Job,response.json()['id']).reference_snapshot).values()))
    assert snapshot['provider'] == 'runpod' and snapshot['reference_id'] == reference['id']
    assert (ROOT/snapshot['path']).read_bytes() == png('red')
    assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code == 200
    capabilities=client.get('/api/providers/capabilities').json()['reference_conditioning']
    assert capabilities['supported'] is True and capabilities['verification'] == 'simulated-only'


def test_runpod_worker_uses_immutable_reference_snapshot_without_network_or_rendering(client, monkeypatch, tmp_path):
    from pathlib import Path
    from uuid import uuid4
    from backend.jobs import worker
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION', 'true')
    monkeypatch.setenv('IMAGE_PROVIDER', 'runpod')
    monkeypatch.setenv('RUNPOD_ENDPOINT_ID', 'fixture-endpoint')
    monkeypatch.setenv('RUNPOD_CHECKPOINT', 'fixture.safetensors')
    monkeypatch.setenv('RUNPOD_IMAGE_MAX_COST_USD', '0.05')
    monkeypatch.setenv('MONTHLY_BUDGET_USD', '5')
    novel=client.post('/api/novels',json={'title':'RunPod immutable reference'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Run,” Kora said.'}).json()
    path=f"/api/chapters/{chapter['id']}";plan=client.post(path+'/analyze').json()
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    image=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Front'},files={'file':('front.png',png('purple'),'image/png')}).json()
    reference=client.post(f"/api/characters/{character['id']}/references",json={'image_asset_id':image['id'],'approved':True,'start_chapter':1}).json()
    plan['scenes'][0]['reference_item_id']=reference['id']
    assert client.put(path+'/plan',json=plan).status_code==200
    estimate=client.get(path+'/estimate').json()
    queued=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'resolution':'preview','max_cost':'0.05','paid_confirmed':True,'approved_estimate_token':estimate['estimate_token']})
    assert queued.status_code==202,queued.text
    job_id=queued.json()['id']
    with Session() as db:
        snapshot=next(iter(json.loads(db.get(Job,job_id).reference_snapshot).values()))
    destination=tmp_path/snapshot['path'];destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes((ROOT/snapshot['path']).read_bytes())
    original=destination.read_bytes();monkeypatch.setattr(worker,'ROOT',tmp_path)
    calls=[]
    class SimulatedProvider:
        def generate(self,prompt,output,check_cancel,*,reference,remote_id,on_submitted):
            calls.append(reference.read_bytes());on_submitted('simulated-remote-id');output.write_bytes(png('blue'))
    monkeypatch.setattr(worker,'image_provider',lambda settings:SimulatedProvider())
    def speech(text,voice,path,*args):
        destination.write_bytes(b'changed after copying');Path(path).write_bytes(b'synthetic speech')
    monkeypatch.setattr(worker.media,'speech',speech)
    monkeypatch.setattr(worker,'duration',lambda path:4.0 if Path(path).name.startswith('scene-') else 1.0)
    commands=[]
    def fake_run(args):
        commands.append(args);Path(args[-1]).write_bytes(b'simulated output')
    monkeypatch.setattr(worker,'run',fake_run)
    assert worker.claim()==job_id;worker.execute(job_id)
    result=client.get(f'/api/jobs/{job_id}').json()
    assert result['status']=='completed',result['error']
    assert calls==[original]
    assert result['reserved_micros']==50000
    m4a=next(args for args in commands if str(args[-1]).endswith('episode.m4a'))
    assert m4a[m4a.index('-c:a')+1]=='copy' and m4a[m4a.index('-map')+1]=='0:a:0'
    from backend.api import main
    monkeypatch.setattr(main,'ROOT',tmp_path)
    assert client.get(f'/api/jobs/{job_id}/exports').json()=={'mp4':True,'mp3':True,'m4a':True,'srt':True}
    assert client.get(f'/api/jobs/{job_id}/files/m4a').content==b'simulated output'
    (tmp_path/'episodes'/str(job_id)/'episode.m4a').unlink()
    assert client.get(f'/api/jobs/{job_id}/exports').json()['m4a'] is False
    assert client.get(f'/api/jobs/{job_id}/files/m4a').status_code==404


def test_runpod_oversized_reference_is_rejected_before_job_is_created(client, monkeypatch):
    from uuid import uuid4
    from backend.services import reference_conditioning
    monkeypatch.setattr(reference_conditioning,'MAX_REFERENCE_BYTES',64)
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true')
    monkeypatch.setenv('IMAGE_PROVIDER','runpod')
    monkeypatch.setenv('RUNPOD_ENDPOINT_ID','fixture-endpoint')
    monkeypatch.setenv('RUNPOD_CHECKPOINT','fixture.safetensors')
    monkeypatch.setenv('RUNPOD_IMAGE_MAX_COST_USD','0.05')
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    novel=client.post('/api/novels',json={'title':'Large RunPod reference'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Run,” Mira said.'}).json()
    path=f"/api/chapters/{chapter['id']}";plan=client.post(path+'/analyze').json()
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    image=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Front'},files={'file':('front.png',png('red'),'image/png')}).json()
    reference=client.post(f"/api/characters/{character['id']}/references",json={'image_asset_id':image['id'],'approved':True,'start_chapter':1}).json()
    plan['scenes'][0]['reference_item_id']=reference['id'];assert client.put(path+'/plan',json=plan).status_code==200
    estimate=client.get(path+'/estimate').json()
    result=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'max_cost':'0.05','paid_confirmed':True,'approved_estimate_token':estimate['estimate_token']})
    assert result.status_code==400 and '6 MiB' in result.text
    assert client.get(path+'/jobs').json()==[]
