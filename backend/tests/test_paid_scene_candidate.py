"""Standalone paid image approval and recovery using synthetic providers only."""
from uuid import UUID, uuid4
from PIL import Image
import pytest
from fastapi import HTTPException
from backend.providers import image as image_module
from backend.schemas import Plan, Scene, Segment


def setup_candidate(client,monkeypatch):
    for key,value in {'IMAGE_PROVIDER':'openai','OPENAI_IMAGE_MODEL':'fixture','OPENAI_IMAGE_MAX_COST_USD':'0.05',
                      'MONTHLY_BUDGET_USD':'5','OPENAI_API_KEY':'fixture','NOVELSTUDIO_ENABLE_PAID_GENERATION':'true'}.items():monkeypatch.setenv(key,value)
    novel=client.post('/api/novels',json={'title':'Paid candidate fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A lantern glows.'}).json()
    scene=Scene(id='one',chapter_id=chapter['id'],description='Lantern',visual_prompt='A lantern',segments=[Segment(kind='narration',speaker='Narrator',text='A lantern glows.')])
    path=f"/api/chapters/{chapter['id']}"
    assert client.put(path+'/plan',json=Plan(scenes=[scene]).model_dump(mode='json')).status_code==200
    params={'scene_id':str(scene.timeline_id),'expected_revision':1}
    quote=client.get(path+'/paid-scene-candidates/estimate',params=params)
    assert quote.status_code==200,quote.text
    body={**params,'estimate_token':quote.json()['estimate_token'],'max_cost':'0.05','paid_confirmed':True}
    return path,body


def test_paid_candidate_requires_approval_and_is_idempotent(client,monkeypatch):
    path,body=setup_candidate(client,monkeypatch);calls=[]
    class Provider:
        def generate(self,prompt,output,check):calls.append(prompt);Image.new('RGB',(64,64),'blue').save(output,format='PNG')
    monkeypatch.setattr(image_module,'image_provider',lambda settings:Provider())
    token=str(uuid4());headers={'Idempotency-Key':token}
    assert client.post(path+'/paid-scene-candidates',json={**body,'paid_confirmed':False},headers=headers).status_code==400
    assert client.post(path+'/paid-scene-candidates',json={**body,'max_cost':'0.01'},headers=headers).status_code==400
    result=client.post(path+'/paid-scene-candidates',json=body,headers=headers)
    assert result.status_code==202,result.text
    assert result.json()['status']=='completed' and result.json()['asset_id']
    assert client.post(path+'/paid-scene-candidates',json=body,headers=headers).json()['status']=='completed'
    assert client.get(f'/api/paid-scene-candidates/{token}').json()['estimate_micros']==50000
    ledger=client.get('/api/usage').json()
    assert any(item['kind']=='scene_candidate' and item['id']==token for item in ledger['standalone_attempts'])
    assert ledger['monthly_reserved_micros']>=50000
    assert len(calls)==1


def test_uncertain_paid_candidate_is_not_resubmitted(client,monkeypatch):
    path,body=setup_candidate(client,monkeypatch);calls=[]
    class Provider:
        def generate(self,prompt,output,check):calls.append(prompt);raise TimeoutError('synthetic timeout')
    monkeypatch.setattr(image_module,'image_provider',lambda settings:Provider())
    token=str(uuid4());headers={'Idempotency-Key':token}
    assert client.post(path+'/paid-scene-candidates',json=body,headers=headers).status_code==502
    assert client.get(f'/api/paid-scene-candidates/{token}').json()['status']=='uncertain'
    assert client.post(path+'/paid-scene-candidates',json=body,headers=headers).json()['status']=='uncertain'
    assert len(calls)==1


def test_runpod_candidate_records_remote_id_before_failure(client,monkeypatch):
    path,body=setup_candidate(client,monkeypatch)
    for key,value in {'IMAGE_PROVIDER':'runpod','RUNPOD_ENDPOINT_ID':'fixture','RUNPOD_CHECKPOINT':'fixture.safetensors',
                      'RUNPOD_IMAGE_MAX_COST_USD':'0.08','RUNPOD_API_KEY':'fixture'}.items():monkeypatch.setenv(key,value)
    params={'scene_id':body['scene_id'],'expected_revision':body['expected_revision']}
    quote=client.get(path+'/paid-scene-candidates/estimate',params=params)
    assert quote.status_code==200,quote.text
    body.update(estimate_token=quote.json()['estimate_token'],max_cost='0.08')
    calls=[]
    class Provider:
        def generate(self,prompt,output,check,*,on_submitted,reference):
            calls.append(prompt);on_submitted('fixture-remote-id')
            from backend.api.main import resume_paid_scene_candidate
            with pytest.raises(HTTPException) as exc:resume_paid_scene_candidate(UUID(token))
            assert exc.value.status_code==409
            raise TimeoutError('synthetic timeout')
    monkeypatch.setattr(image_module,'image_provider',lambda settings:Provider())
    token=str(uuid4());headers={'Idempotency-Key':token}
    assert client.post(path+'/paid-scene-candidates',json=body,headers=headers).status_code==502
    state=client.get(f'/api/paid-scene-candidates/{token}').json()
    assert state['status']=='uncertain' and state['remote_id']=='fixture-remote-id'
    assert client.post(path+'/paid-scene-candidates',json=body,headers=headers).json()['remote_id']=='fixture-remote-id'
    assert len(calls)==1
    class RecoveryProvider:
        def generate(self,prompt,output,check,*,remote_id):
            assert remote_id=='fixture-remote-id';calls.append('poll');Image.new('RGB',(64,64),'green').save(output,format='PNG')
    monkeypatch.setattr(image_module,'image_provider',lambda settings:RecoveryProvider())
    resumed=client.post(f'/api/paid-scene-candidates/{token}/resume')
    assert resumed.status_code==200,resumed.text
    assert resumed.json()['status']=='completed' and resumed.json()['asset_id']
    assert calls[-1]=='poll' and len(calls)==2
    assert client.post(f'/api/paid-scene-candidates/{token}/resume').json()['status']=='completed'
    assert len(calls)==2
