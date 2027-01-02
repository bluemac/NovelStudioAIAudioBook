"""Paid animation candidates with synthetic provider output and no media rendering."""
import io
import json
from uuid import UUID, uuid4
from PIL import Image
import pytest
from fastapi import HTTPException
from backend.database.db import Session
from backend.models import Chapter
from backend.schemas import AnimationTake, Plan, Scene, Segment
from backend.services.animation_candidates import snapshot_animation_candidates
from backend.providers.video import local_http,runpod_hailuo


@pytest.fixture(autouse=True)
def clean_candidate_reservations():
    # The suite shares one isolated database; synthetic paid attempts must not
    # consume the monthly budget of unrelated tests that run afterward.
    from sqlalchemy import delete, select
    from backend.models import PaidAnimationCandidateAttempt
    with Session() as db:
        existing = set(db.scalars(select(PaidAnimationCandidateAttempt.token)))
    yield
    with Session() as db:
        created = set(db.scalars(select(PaidAnimationCandidateAttempt.token))) - existing
        if created:
            db.execute(delete(PaidAnimationCandidateAttempt).where(PaidAnimationCandidateAttempt.token.in_(created)))
            db.commit()


def test_paid_animation_candidate_approval_preview_and_exact_reuse(client,monkeypatch):
    for key,value in {'VIDEO_PROVIDER':'runpod_hailuo','MONTHLY_BUDGET_USD':'5','RUNPOD_VIDEO_6S_MAX_COST_USD':'0.20',
        'RUNPOD_VIDEO_10S_MAX_COST_USD':'0.40','NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNPOD_API_KEY':'fixture'}.items():monkeypatch.setenv(key,value)
    calls=[]
    class Provider:
        def generate(self,image,prompt,duration,output,check,*,authorize,on_submitted,on_response):
            assert authorize();calls.append(prompt);on_submitted('fixture-video-id');on_response({'cost':0.18});output.write_bytes(b'synthetic video bytes')
    monkeypatch.setattr(runpod_hailuo,'RunpodHailuoProvider',lambda:Provider())
    monkeypatch.setattr(local_http,'probe_video',lambda *args,**kwargs:None)
    novel=client.post('/api/novels',json={'title':'Animation candidate fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Mira crosses.'}).json()
    image=io.BytesIO();Image.new('RGB',(320,320),'blue').save(image,format='PNG')
    asset=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Scene'},files={'file':('scene.png',image.getvalue(),'image/png')}).json()
    scene=Scene(id='one',chapter_id=chapter['id'],description='Bridge',visual_prompt='Bridge',image_asset_id=asset['id'],animation_prompt='A slow pan',animation_priority=7,segments=[Segment(kind='narration',speaker='Narrator',text='Mira crosses.')])
    path=f"/api/chapters/{chapter['id']}";plan=Plan(scenes=[scene]);assert client.put(path+'/plan',json=plan.model_dump(mode='json')).status_code==200
    params={'scene_id':str(scene.timeline_id),'expected_revision':1,'clip_seconds':6}
    quote=client.get(path+'/paid-animation-candidates/estimate',params=params)
    assert quote.status_code==200,quote.text
    body={**params,'estimate_token':quote.json()['estimate_token'],'max_cost':'0.20','paid_confirmed':True};token=str(uuid4());headers={'Idempotency-Key':token}
    assert client.post(path+'/paid-animation-candidates',json={**body,'paid_confirmed':False},headers=headers).status_code==400
    response=client.post(path+'/paid-animation-candidates',json=body,headers=headers)
    assert response.status_code==202,response.text
    assert response.json()['status']=='completed' and response.json()['confirmed_micros']==180000
    assert client.get(f'/api/paid-animation-candidates/{token}/video').content==b'synthetic video bytes'
    assert client.post(path+'/paid-animation-candidates',json=body,headers=headers).json()['status']=='completed'
    assert len(calls)==1
    scene.animation_candidate_id=UUID(token);scene.animation_candidate_seconds=6
    allocation={'settings':{'provider':'runpod_hailuo'},'allocations':[{'scene_id':str(scene.timeline_id),'clips':[6]}]}
    with Session() as db:
        assert snapshot_animation_candidates(db,db.get(Chapter,chapter['id']),Plan(scenes=[scene]),None) is None
        saved=snapshot_animation_candidates(db,db.get(Chapter,chapter['id']),Plan(scenes=[scene]),json.dumps(allocation))
        assert json.loads(saved)['candidates'][str(scene.timeline_id)]['token']==token
        quality_allocation={**allocation,'settings':{'provider':'runpod_hailuo','go_fast':False}}
        with pytest.raises(HTTPException,match='quality setting'):
            snapshot_animation_candidates(db,db.get(Chapter,chapter['id']),Plan(scenes=[scene]),json.dumps(quality_allocation))
        scene.animation_takes=[AnimationTake(start=0,end=6,motion_prompt='A different take')]
        with pytest.raises(HTTPException,match='cannot be combined'):
            snapshot_animation_candidates(db,db.get(Chapter,chapter['id']),Plan(scenes=[scene]),json.dumps(allocation))
        scene.animation_takes=[]
        scene.animation_prompt='Changed direction'
        with pytest.raises(HTTPException) as exc:snapshot_animation_candidates(db,db.get(Chapter,chapter['id']),Plan(scenes=[scene]),json.dumps(allocation))
        assert exc.value.status_code==409
    ledger=client.get('/api/usage').json()
    assert any(item['kind']=='animation_candidate' and item['id']==token for item in ledger['standalone_attempts'])


def test_animation_candidate_recovers_known_job_without_resubmission(client,monkeypatch):
    for key,value in {'VIDEO_PROVIDER':'runpod_hailuo','MONTHLY_BUDGET_USD':'5','RUNPOD_VIDEO_6S_MAX_COST_USD':'0.20',
        'RUNPOD_VIDEO_10S_MAX_COST_USD':'0.40','NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNPOD_API_KEY':'fixture'}.items():monkeypatch.setenv(key,value)
    calls=[]
    class InitialProvider:
        def generate(self,image,prompt,duration,output,check,*,authorize,on_submitted,on_response):
            assert authorize();calls.append('submit');on_submitted('existing-video-id')
            from backend.api.main import resume_paid_animation_candidate
            with pytest.raises(HTTPException) as exc:resume_paid_animation_candidate(UUID(token))
            assert exc.value.status_code==409
            raise TimeoutError('synthetic timeout')
    monkeypatch.setattr(runpod_hailuo,'RunpodHailuoProvider',lambda:InitialProvider())
    monkeypatch.setattr(local_http,'probe_video',lambda *args,**kwargs:None)
    novel=client.post('/api/novels',json={'title':'Animation recovery fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'The gate opens.'}).json()
    image=io.BytesIO();Image.new('RGB',(320,320),'blue').save(image,format='PNG')
    asset=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Scene'},files={'file':('scene.png',image.getvalue(),'image/png')}).json()
    scene=Scene(id='one',chapter_id=chapter['id'],description='Gate',visual_prompt='Gate',image_asset_id=asset['id'],animation_prompt='Gate opens',animation_priority=7,segments=[Segment(kind='narration',speaker='Narrator',text='The gate opens.')])
    path=f"/api/chapters/{chapter['id']}";assert client.put(path+'/plan',json=Plan(scenes=[scene]).model_dump(mode='json')).status_code==200
    params={'scene_id':str(scene.timeline_id),'expected_revision':1,'clip_seconds':6}
    quote=client.get(path+'/paid-animation-candidates/estimate',params=params).json()
    token=str(uuid4());body={**params,'estimate_token':quote['estimate_token'],'max_cost':'0.20','paid_confirmed':True}
    assert client.post(path+'/paid-animation-candidates',json=body,headers={'Idempotency-Key':token}).status_code==502
    assert client.get(f'/api/paid-animation-candidates/{token}').json()['remote_id']=='existing-video-id'
    class RecoveryProvider:
        def generate(self,image,prompt,duration,output,check,*,remote_id,on_response):
            assert remote_id=='existing-video-id' and not output.exists();calls.append('poll');on_response({'cost':0.19});output.write_bytes(b'synthetic recovered video')
    monkeypatch.setattr(runpod_hailuo,'RunpodHailuoProvider',lambda:RecoveryProvider())
    result=client.post(f'/api/paid-animation-candidates/{token}/resume')
    assert result.status_code==200,result.text
    assert result.json()['status']=='completed' and calls==['submit','poll']
    assert client.post(f'/api/paid-animation-candidates/{token}/resume').json()['status']=='completed'
    assert calls==['submit','poll']


def test_approved_animation_candidate_reused_in_synthetic_episode(client,monkeypatch):
    from pathlib import Path
    from backend.jobs import worker
    for key,value in {'VIDEO_PROVIDER':'runpod_hailuo','MONTHLY_BUDGET_USD':'5','RUNPOD_VIDEO_6S_MAX_COST_USD':'0.20',
        'RUNPOD_VIDEO_10S_MAX_COST_USD':'0.40','NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNPOD_API_KEY':'fixture'}.items():monkeypatch.setenv(key,value)
    calls=[]
    class Provider:
        def generate(self,image,prompt,duration,output,check,*,authorize,on_submitted,on_response):
            assert authorize();calls.append('submit');on_submitted('candidate-video-id');on_response({'cost':0.18});output.write_bytes(b'synthetic animation')
    monkeypatch.setattr(runpod_hailuo,'RunpodHailuoProvider',lambda:Provider())
    monkeypatch.setattr(local_http,'probe_video',lambda *args,**kwargs:None)
    monkeypatch.setattr(worker,'probe_video',lambda *args,**kwargs:None)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'synthetic speech'))
    monkeypatch.setattr(worker,'ensure_audio_cache_integrity',lambda *args:None)
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'synthetic output'))
    novel=client.post('/api/novels',json={'title':'Candidate episode fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Mira crosses.'}).json()
    image=io.BytesIO();Image.new('RGB',(320,320),'blue').save(image,format='PNG')
    asset=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Scene'},files={'file':('scene.png',image.getvalue(),'image/png')}).json()
    scene=Scene(id='one',chapter_id=chapter['id'],description='Bridge',visual_prompt='Bridge',image_asset_id=asset['id'],animation_prompt='A slow pan',animation_priority=7,segments=[Segment(kind='narration',speaker='Narrator',text='Mira crosses.')])
    path=f"/api/chapters/{chapter['id']}";assert client.put(path+'/plan',json=Plan(scenes=[scene]).model_dump(mode='json')).status_code==200
    params={'scene_id':str(scene.timeline_id),'expected_revision':1,'clip_seconds':6};quote=client.get(path+'/paid-animation-candidates/estimate',params=params).json()
    token=str(uuid4());body={**params,'estimate_token':quote['estimate_token'],'max_cost':'0.20','paid_confirmed':True}
    assert client.post(path+'/paid-animation-candidates',json=body,headers={'Idempotency-Key':token}).status_code==202
    scene.animation_candidate_id=UUID(token);scene.animation_candidate_seconds=6
    assert client.put(path+'/plan',json=Plan(scenes=[scene]).model_dump(mode='json')).status_code==200
    revision=client.get(path+'/plan-revisions').json()['current_revision']
    # Reusing an already-paid clip requires no new monthly reservation.
    monkeypatch.setenv('MONTHLY_BUDGET_USD','0.10')
    allocation=client.post(path+'/animation-estimate',json={'mode':'cinematic','max_seconds':6,'max_cost_micros':0,'expected_plan_revision':revision}).json()
    estimate=client.get(path+'/estimate',params={'animation_mode':'cinematic','max_animated_seconds':6,'max_animation_cost_micros':0}).json()
    assert allocation['estimated_cost_micros']==0 and estimate['video_estimated_micros']==0
    job={'expected_plan_revision':revision,'animation_mode':'cinematic','max_animated_seconds':6,'max_animation_cost_micros':0,
         'animation_estimate_token':allocation['estimate_token'],'resolution':'720p','max_cost':'0','approved_estimate_token':estimate['estimate_token'],'paid_confirmed':True}
    created=client.post(path+'/jobs',json=job,headers={'Idempotency-Key':str(uuid4())})
    assert created.status_code==202,created.text
    job_id=created.json()['id'];assert worker.claim()==job_id;worker.execute(job_id)
    result=client.get(f'/api/jobs/{job_id}').json();assert result['status']=='completed',result['error']
    timeline=client.get(f'/api/jobs/{job_id}/timeline').json()
    assert timeline['scenes'][0]['animation']['candidate_id']==token and calls==['submit']
