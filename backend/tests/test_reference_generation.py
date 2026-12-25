import json
import pytest

from backend.database.db import Session
from backend.jobs import worker
from backend.models import ReferenceGenerationJob


def character(client):
    novel=client.post('/api/novels',json={'title':'Reference generation'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Hello,” Mira said.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    return client.get(f"/api/novels/{novel['id']}/characters").json()[0]


def test_mock_reference_job_creates_unapproved_candidate_and_provenance(client,monkeypatch):
    monkeypatch.setenv('IMAGE_PROVIDER','mock')
    person=character(client); endpoint=f"/api/characters/{person['id']}/reference-jobs"
    created=client.post(endpoint)
    assert created.status_code==202
    job_id=created.json()['id']
    assert client.post(endpoint).status_code==409
    assert worker.claim_reference()==job_id
    worker.execute_reference(job_id)
    state=client.get(endpoint).json()[0]
    assert state['status']=='completed' and state['reference_id']
    item=client.get(f"/api/characters/{person['id']}/references").json()[0]
    assert item['approved']==0 and item['id']==state['reference_id']
    provenance=json.loads(item['generation_json'])
    assert provenance['provider']=='mock' and provenance['workflow']=='mock-placeholder'
    assert 'front, side, and back' in provenance['prompt']
    import io
    from PIL import Image
    buffer=io.BytesIO(); Image.new('RGB',(16,16),'green').save(buffer,format='PNG')
    image=client.post(f"/api/novels/{person['novel_id']}/images",data={'name':'Replacement'},files={'file':('replacement.png',buffer.getvalue(),'image/png')}).json()
    changed=client.put(f"/api/characters/{person['id']}/references/{item['id']}",json={'image_asset_id':image['id']})
    assert changed.status_code==200 and changed.json()['generation_json'] is None
    assert client.delete(f"/api/characters/{person['id']}/references/{item['id']}").status_code==204
    assert client.get(endpoint).json()[0]['reference_id'] is None


def test_reference_job_failure_retry_and_recovery(client,monkeypatch,tmp_path):
    monkeypatch.setenv('IMAGE_PROVIDER','mock')
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    person=character(client); endpoint=f"/api/characters/{person['id']}/reference-jobs"
    job_id=client.post(endpoint).json()['id']
    assert worker.claim_reference()==job_id


    class Broken:
        def generate(self,prompt,output,*args,**kwargs):
            output.write_bytes(b'partial image')
            raise RuntimeError('simulated image failure')
    original=worker.image_provider
    monkeypatch.setattr(worker,'image_provider',lambda settings: Broken())
    worker.execute_reference(job_id)
    assert client.get(endpoint).json()[0]['status']=='failed'
    error = client.get(endpoint).json()[0]['error']
    assert 'Image provider failed' in error
    assert 'simulated image failure' not in error
    assert not list((tmp_path/'cache').glob('*.tmp.png'))
    monkeypatch.setattr(worker,'image_provider',original)
    assert client.post(f'/api/reference-jobs/{job_id}/retry').status_code==200
    assert worker.claim_reference()==job_id
    worker.recover_interrupted_jobs()
    assert client.get(endpoint).json()[0]['status']=='queued'
    assert worker.claim_reference()==job_id
    worker.execute_reference(job_id)
    assert client.get(endpoint).json()[0]['status']=='completed'
    cancelled=client.post(endpoint).json()['id']
    assert client.post(f'/api/reference-jobs/{cancelled}/cancel').json()['status']=='cancelled'
    assert worker.claim_reference() is None
    with Session() as db: assert db.get(ReferenceGenerationJob,cancelled).cancel_requested==1


def test_episode_image_failure_removes_partial_file(client, monkeypatch, tmp_path):
    from pathlib import Path
    monkeypatch.setattr(worker, 'ROOT', tmp_path)
    monkeypatch.setattr(worker.media, 'speech', lambda text, voice, output, *args: Path(output).write_bytes(b'audio'))
    monkeypatch.setattr(worker, 'duration', lambda path: 1.0)
    monkeypatch.setattr(worker, 'run', lambda args: Path(args[-1]).write_bytes(b'audio'))
    class Broken:
        def generate(self, prompt, output, *args, **kwargs):
            output.write_bytes(b'partial image')
            raise RuntimeError('private provider response')
    monkeypatch.setattr(worker, 'image_provider', lambda settings: Broken())
    novel = client.post('/api/novels', json={'title': 'Partial image cleanup'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'number': 1, 'title': 'One', 'text': 'A star fell.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    response = client.post(f"/api/chapters/{chapter['id']}/jobs", json={'resolution': 'preview'})
    assert response.status_code == 202
    job_id = response.json()['id']
    assert worker.claim() == job_id
    worker.execute(job_id)
    state = client.get(f'/api/jobs/{job_id}').json()
    assert state['status'] == 'failed' and 'Image provider failed' in state['error']
    assert 'private provider response' not in state['error']
    assert not list(tmp_path.rglob('*.tmp.png'))


def test_paid_reference_generation_fails_closed(client,monkeypatch):
    person=character(client)
    monkeypatch.setenv('IMAGE_PROVIDER','openai')
    monkeypatch.setenv('OPENAI_IMAGE_MODEL','test-model')
    monkeypatch.setenv('OPENAI_IMAGE_MAX_COST_USD','0.05')
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    assert client.post(f"/api/characters/{person['id']}/reference-jobs").status_code==403


def test_reference_cancel_racing_claim_requests_running_cancellation(client,monkeypatch):
    from backend.api import main
    person=character(client);endpoint=f"/api/characters/{person['id']}/reference-jobs"
    job_id=client.post(endpoint).json()['id']
    original_require=main.require
    def claim_after_read(db, cls, item_id):
        result=original_require(db, cls, item_id)
        if cls is ReferenceGenerationJob and item_id==job_id:
            assert worker.claim_reference()==job_id
        return result
    monkeypatch.setattr(main,'require',claim_after_read)
    response=client.post(f'/api/reference-jobs/{job_id}/cancel')
    assert response.status_code==200
    assert response.json()['status']=='running' and response.json()['cancel_requested'] is True
    with Session() as db: assert db.get(ReferenceGenerationJob,job_id).cancel_requested==1
    worker.execute_reference(job_id)
    assert client.get(endpoint).json()[0]['status']=='cancelled'


def test_reference_cancel_rejects_job_that_started_finalizing(client,monkeypatch):
    from backend.api import main
    person=character(client);endpoint=f"/api/characters/{person['id']}/reference-jobs"
    job_id=client.post(endpoint).json()['id']
    original_require=main.require
    def finalize_after_read(db, cls, item_id):
        result=original_require(db, cls, item_id)
        if cls is ReferenceGenerationJob and item_id==job_id:
            with Session() as other:
                other.get(ReferenceGenerationJob,job_id).status='finalizing';other.commit()
        return result
    monkeypatch.setattr(main,'require',finalize_after_read)
    assert client.post(f'/api/reference-jobs/{job_id}/cancel').status_code==409
    with Session() as db:
        job=db.get(ReferenceGenerationJob,job_id)
        assert job.status=='finalizing' and job.cancel_requested==0
        job.status='failed';db.commit()


def test_reference_retry_cannot_requeue_a_job_already_claimed(client,monkeypatch):
    from backend.api import main
    person=character(client);endpoint=f"/api/characters/{person['id']}/reference-jobs"
    job_id=client.post(endpoint).json()['id']
    with Session() as db:
        db.get(ReferenceGenerationJob,job_id).status='failed';db.commit()
    original_require=main.require
    def claim_after_read(db,cls,item_id):
        result=original_require(db,cls,item_id)
        if cls is ReferenceGenerationJob and item_id==job_id:
            with Session() as other:
                other.get(ReferenceGenerationJob,job_id).status='running';other.commit()
        return result
    monkeypatch.setattr(main,'require',claim_after_read)
    assert client.post(f'/api/reference-jobs/{job_id}/retry').status_code==409
    with Session() as db:
        job=db.get(ReferenceGenerationJob,job_id)
        assert job.status=='running'
        job.status='failed';db.commit()


def test_finalizing_reference_job_blocks_another_job(client, monkeypatch):
    monkeypatch.setenv('IMAGE_PROVIDER', 'mock')
    person=character(client); endpoint=f"/api/characters/{person['id']}/reference-jobs"
    job_id=client.post(endpoint).json()['id']
    with Session() as db:
        db.get(ReferenceGenerationJob,job_id).status='finalizing'
        db.commit()
    try:
        response=client.post(endpoint)
        assert response.status_code==409
        assert 'already active' in response.json()['detail']
    finally:
        with Session() as db:
            db.get(ReferenceGenerationJob,job_id).status='failed'
            db.commit()


@pytest.mark.parametrize('damage', ['changed', 'missing'])
def test_reference_cache_damage_requires_new_job(client, monkeypatch, tmp_path, damage):
    monkeypatch.setenv('IMAGE_PROVIDER', 'mock')
    monkeypatch.setattr(worker, 'ROOT', tmp_path)
    person=character(client); endpoint=f"/api/characters/{person['id']}/reference-jobs"
    job_id=client.post(endpoint).json()['id']
    assert worker.claim_reference()==job_id
    worker.execute_reference(job_id)
    assert client.get(endpoint).json()[0]['status']=='completed'
    cached=next((tmp_path/'cache').glob('*.png'))
    if damage=='changed': cached.write_bytes(b'changed')
    else: cached.unlink()
    # Model a failed finalization after cache publication, then retry the job.
    with Session() as db:
        db.get(ReferenceGenerationJob,job_id).status='failed'
        db.commit()
    assert client.post(f'/api/reference-jobs/{job_id}/retry').status_code==200
    assert worker.claim_reference()==job_id
    worker.execute_reference(job_id)
    state=client.get(endpoint).json()[0]
    assert state['status']=='failed' and 'new character reference generation job' in state['error']
    new_id=client.post(endpoint).json()['id']
    assert new_id != job_id and worker.claim_reference()==new_id
    worker.execute_reference(new_id)
    assert client.get(endpoint).json()[0]['status']=='completed'


@pytest.mark.parametrize('kind',['changed','symlink'])
def test_generated_reference_refuses_damaged_existing_illustration(client,monkeypatch,tmp_path,kind):
    import hashlib
    monkeypatch.setenv('IMAGE_PROVIDER','mock')
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    person=character(client);endpoint=f"/api/characters/{person['id']}/reference-jobs"
    job_id=client.post(endpoint).json()['id']
    content=b'generated mock reference bytes'
    class FakeImage:
        def generate(self,prompt,output,check,**kwargs): output.write_bytes(content)
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    folder=tmp_path/'novels'/str(person['novel_id'])/'illustrations';folder.mkdir(parents=True)
    target=folder/(hashlib.sha256(content).hexdigest()+'.png')
    if kind=='symlink':
        other=tmp_path/'outside';other.write_bytes(content)
        try: target.symlink_to(other)
        except (OSError,NotImplementedError): pytest.skip('Symlinks are unavailable on this platform')
    else: target.write_bytes(b'corrupted')
    assert worker.claim_reference()==job_id
    worker.execute_reference(job_id)
    state=client.get(endpoint).json()[0]
    assert state['status']=='failed' and 'illustration storage' in state['error']
    assert client.get(f"/api/characters/{person['id']}/references").json()==[]
    assert target.read_bytes()==(content if kind=='symlink' else b'corrupted')


def test_reference_job_history_is_paginated_and_character_scoped(client):
    from backend.database.db import Session
    from backend.models import ReferenceGenerationJob
    novel=client.post('/api/novels',json={'title':'Reference history'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Go,” Mira said.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    with Session() as db:
        db.add_all([ReferenceGenerationJob(character_id=character['id'],status='completed',prompt=f'job {index}',image_config='{}') for index in range(25)])
        db.commit()
    url=f"/api/characters/{character['id']}/reference-jobs"
    newest=client.get(url).json();assert len(newest)==20
    older=client.get(url,params={'before_id':newest[-1]['id'],'limit':20}).json()
    assert len(older)==5 and all(job['id']<newest[-1]['id'] for job in older)
    assert len({job['id'] for job in newest+older})==25
    assert client.get(url,params={'limit':101}).status_code==422
    assert client.get(url,params={'before_id':2**63}).status_code==422


def test_uncertain_comfy_reference_submission_is_not_repeated_on_retry(client,monkeypatch,tmp_path):
    monkeypatch.setenv('IMAGE_PROVIDER','comfyui')
    monkeypatch.setenv('COMFYUI_CHECKPOINT','test.safetensors')
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    person=character(client);endpoint=f"/api/characters/{person['id']}/reference-jobs"
    calls=[]
    class Simulated:
        def generate(self,prompt,output,check,**kwargs):
            calls.append(prompt)
            if len(calls)==1: raise TimeoutError('response lost after submission')
            output.write_bytes(b'simulated reference image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:Simulated())
    job_id=client.post(endpoint).json()['id']
    assert worker.claim_reference()==job_id;worker.execute_reference(job_id)
    assert client.get(f'/api/reference-jobs/{job_id}').json()['status']=='failed'
    assert len(list((tmp_path/'cache').glob('*.reference.pending')))==1
    assert client.post(f'/api/reference-jobs/{job_id}/retry').status_code==200
    assert worker.claim_reference()==job_id;worker.execute_reference(job_id)
    state=client.get(f'/api/reference-jobs/{job_id}').json()
    assert state['status']=='failed' and 'may still have run' in state['error']
    assert len(calls)==1
    new_id=client.post(endpoint).json()['id']
    assert worker.claim_reference()==new_id;worker.execute_reference(new_id)
    assert client.get(f'/api/reference-jobs/{new_id}').json()['status']=='completed'
    assert len(calls)==2
    assert len(list((tmp_path/'cache').glob('*.reference.pending')))==1


def test_reference_cancellation_before_provider_slot_keeps_retry_available(client,monkeypatch,tmp_path):
    from contextlib import contextmanager
    monkeypatch.setenv('IMAGE_PROVIDER','comfyui')
    monkeypatch.setenv('COMFYUI_CHECKPOINT','test.safetensors')
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    person=character(client);endpoint=f"/api/characters/{person['id']}/reference-jobs"
    job_id=client.post(endpoint).json()['id'];original_slot=worker.provider_slot
    @contextmanager
    def cancelled_before_slot(*args,**kwargs):
        raise InterruptedError('Cancelled by user')
        yield
    monkeypatch.setattr(worker,'provider_slot',cancelled_before_slot)
    assert worker.claim_reference()==job_id;worker.execute_reference(job_id)
    assert client.get(f'/api/reference-jobs/{job_id}').json()['status']=='cancelled'
    assert not list((tmp_path/'cache').glob('*.reference.pending'))
    monkeypatch.setattr(worker,'provider_slot',original_slot)
    class Simulated:
        def generate(self,prompt,output,check,**kwargs): output.write_bytes(b'simulated reference image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:Simulated())
    assert client.post(f'/api/reference-jobs/{job_id}/retry').status_code==200
    assert worker.claim_reference()==job_id;worker.execute_reference(job_id)
    assert client.get(f'/api/reference-jobs/{job_id}').json()['status']=='completed'


def test_uncertain_comfy_scene_image_is_not_resubmitted_on_retry(client,monkeypatch,tmp_path):
    from pathlib import Path
    from backend.models import Job
    monkeypatch.setenv('IMAGE_PROVIDER','comfyui')
    monkeypatch.setenv('COMFYUI_CHECKPOINT','test.safetensors')
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,output,*args:Path(output).write_bytes(b'speech'))
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'simulated media'))
    calls=[]
    class Simulated:
        def generate(self,prompt,output,check,**kwargs):
            calls.append(prompt);raise TimeoutError('response lost after submission')
    monkeypatch.setattr(worker,'image_provider',lambda settings:Simulated())
    novel=client.post('/api/novels',json={'title':'Uncertain scene image'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'A dragon woke.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview','max_images':2}).json()
    assert worker.claim()==job['id'];worker.execute(job['id'])
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='failed'
    assert len(list((tmp_path/'cache').glob('*.image.pending')))==1
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code==200
    assert worker.claim()==job['id'];worker.execute(job['id'])
    result=client.get(f"/api/jobs/{job['id']}").json()
    assert result['status']=='failed' and 'may still have run' in result['error']
    assert len(calls)==1
    with Session() as db: assert db.get(Job,job['id']).images_attempted==1


def test_scene_cancellation_before_comfy_slot_does_not_leave_pending_submission(client,monkeypatch,tmp_path):
    from contextlib import contextmanager
    from pathlib import Path
    monkeypatch.setenv('IMAGE_PROVIDER','comfyui');monkeypatch.setenv('COMFYUI_CHECKPOINT','test.safetensors')
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,output,*args:Path(output).write_bytes(b'speech'))
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'simulated media'))
    original_slot=worker.provider_slot
    @contextmanager
    def slot(kind,check):
        if kind=='comfyui': raise InterruptedError('Cancelled by user')
        with original_slot(kind,check): yield
    monkeypatch.setattr(worker,'provider_slot',slot)
    novel=client.post('/api/novels',json={'title':'Cancelled before image submission'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'A dragon woke.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={'resolution':'preview','max_images':2}).json()
    assert worker.claim()==job['id'];worker.execute(job['id'])
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='cancelled'
    assert not list((tmp_path/'cache').glob('*.image.pending'))
    monkeypatch.setattr(worker,'provider_slot',original_slot)
    class Simulated:
        def generate(self,prompt,output,check,**kwargs):output.write_bytes(b'simulated image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:Simulated())
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code==200
    assert worker.claim()==job['id'];worker.execute(job['id'])
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='completed'


def test_runpod_reference_approval_recovery_and_reservation(client, monkeypatch, tmp_path):
    from uuid import uuid4
    from PIL import Image
    from backend.models import PaidReferenceAttempt
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    person=character(client)
    for name,value in {'IMAGE_PROVIDER':'runpod','RUNPOD_ENDPOINT_ID':'offline-test','RUNPOD_CHECKPOINT':'model.safetensors',
                       'RUNPOD_IMAGE_MAX_COST_USD':'0.1','MONTHLY_BUDGET_USD':'50',
                       'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNPOD_API_KEY':'offline-only'}.items():
        monkeypatch.setenv(name,value)
    root=f"/api/characters/{person['id']}"
    quote=client.get(root+'/reference-estimate').json()
    assert quote['estimate_micros']==100000
    key=str(uuid4());headers={'Idempotency-Key':key}
    assert client.post(root+'/reference-jobs',headers=headers).status_code==400
    approval={'estimate_token':quote['estimate_token'],'max_cost':'0.100000','paid_confirmed':True}
    created=client.post(root+'/reference-jobs',headers=headers,json=approval)
    assert created.status_code==202,created.text
    job_id=created.json()['id']
    assert client.post(root+'/reference-jobs',headers=headers,json=approval).json()['id']==job_id
    assert any(a['kind']=='reference' and a['id']==str(job_id) for a in client.get('/api/usage').json()['standalone_attempts'])
    assert client.post(f'/api/usage/exposure/reference/{job_id}/review',json={'checked_provider':True}).status_code==409
    calls=[]
    class Provider:
        def generate(self,prompt,output,check_cancel,*,remote_id,on_submitted):
            calls.append(remote_id)
            if len(calls)==1:
                on_submitted('offline-remote-id')
                raise TimeoutError('simulated status failure')
            assert remote_id=='offline-remote-id'
            Image.new('RGB',(16,16),'green').save(output,format='PNG')
    monkeypatch.setattr(worker,'image_provider',lambda settings:Provider())
    assert worker.claim_reference()==job_id
    worker.execute_reference(job_id)
    assert client.get(f'/api/reference-jobs/{job_id}').json()['status']=='failed'
    with Session() as db: assert db.get(PaidReferenceAttempt,job_id).remote_id=='offline-remote-id'
    assert client.post(f'/api/reference-jobs/{job_id}/retry').status_code==200
    assert worker.claim_reference()==job_id
    worker.execute_reference(job_id)
    state=client.get(f'/api/reference-jobs/{job_id}').json()
    assert state['status']=='completed' and calls==[None,'offline-remote-id']
    item=client.get(root+'/references').json()[0]
    assert item['approved']==0 and json.loads(item['generation_json'])['provider']=='runpod'
    assert client.post(f'/api/usage/exposure/reference/{job_id}/review',json={'checked_provider':True}).status_code==200


def test_runpod_reference_unknown_submission_is_never_resubmitted(client,monkeypatch,tmp_path):
    from uuid import uuid4
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    person=character(client)
    for name,value in {'IMAGE_PROVIDER':'runpod','RUNPOD_ENDPOINT_ID':'offline-test','RUNPOD_CHECKPOINT':'model.safetensors',
                       'RUNPOD_IMAGE_MAX_COST_USD':'0.1','MONTHLY_BUDGET_USD':'50',
                       'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNPOD_API_KEY':'offline-only'}.items(): monkeypatch.setenv(name,value)
    root=f"/api/characters/{person['id']}";quote=client.get(root+'/reference-estimate').json()
    response=client.post(root+'/reference-jobs',headers={'Idempotency-Key':str(uuid4())},json={'estimate_token':quote['estimate_token'],'max_cost':'0.1','paid_confirmed':True})
    assert response.status_code==202,response.text
    job_id=response.json()['id'];calls=[]
    class Provider:
        def generate(self,*args,**kwargs): calls.append(1);raise TimeoutError('simulated lost response')
    monkeypatch.setattr(worker,'image_provider',lambda settings:Provider())
    assert worker.claim_reference()==job_id;worker.execute_reference(job_id)
    assert client.post(f'/api/reference-jobs/{job_id}/retry').status_code==200
    assert worker.claim_reference()==job_id;worker.execute_reference(job_id)
    result=client.get(f'/api/reference-jobs/{job_id}').json()
    assert result['status']=='failed' and 'may have succeeded' in result['error'] and calls==[1]


def test_runpod_reference_rejects_stale_or_underfunded_approval(client,monkeypatch):
    from uuid import uuid4
    person=character(client)
    for name,value in {'IMAGE_PROVIDER':'runpod','RUNPOD_ENDPOINT_ID':'offline-test','RUNPOD_CHECKPOINT':'model.safetensors',
                       'RUNPOD_IMAGE_MAX_COST_USD':'0.1','MONTHLY_BUDGET_USD':'50',
                       'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNPOD_API_KEY':'offline-only'}.items(): monkeypatch.setenv(name,value)
    root=f"/api/characters/{person['id']}";quote=client.get(root+'/reference-estimate').json()
    approval={'estimate_token':quote['estimate_token'],'max_cost':'0.05','paid_confirmed':True}
    headers={'Idempotency-Key':str(uuid4())}
    assert client.post(root+'/reference-jobs',headers=headers,json=approval).status_code==400
    approval['max_cost']='0.1';monkeypatch.setenv('RUNPOD_IMAGE_MAX_COST_USD','0.2')
    assert client.post(root+'/reference-jobs',headers=headers,json=approval).status_code==409
    quote=client.get(root+'/reference-estimate').json();approval.update(estimate_token=quote['estimate_token'],max_cost='0.2')
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','false')
    assert client.post(root+'/reference-jobs',headers=headers,json=approval).status_code==403
    assert client.get(root+'/reference-jobs').json()==[]
