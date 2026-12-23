"""Paid animation approval uses synthetic data; no provider or rendering calls."""
from uuid import uuid4


def test_paid_video_requires_combined_estimate_and_explicit_approval(client,monkeypatch):
    for key,value in {'VIDEO_PROVIDER':'runpod_hailuo','MONTHLY_BUDGET_USD':'5',
        'RUNPOD_VIDEO_6S_MAX_COST_USD':'0.20','RUNPOD_VIDEO_10S_MAX_COST_USD':'0.40',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNPOD_API_KEY':'fixture'}.items():monkeypatch.setenv(key,value)
    novel=client.post('/api/novels',json={'title':'Paid animation'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}";plan=client.post(path+'/analyze').json()
    plan['scenes'][0]['animation_prompt']='The gate opens';plan['scenes'][0]['animation_priority']=8
    assert client.put(path+'/plan',json=plan).status_code==200
    rev=client.get(path+'/plan-revisions').json()['current_revision']
    request={'mode':'cinematic','max_seconds':6,'max_cost_micros':200000,'expected_plan_revision':rev}
    animation=client.post(path+'/animation-estimate',json=request)
    assert animation.status_code==200,animation.text
    animation=animation.json();assert animation['estimated_cost_micros']==200000 and animation['generation_available']
    params={'animation_mode':'cinematic','max_animated_seconds':6,'max_animation_cost_micros':200000}
    estimate=client.get(path+'/estimate',params=params).json()
    assert estimate['paid_required'] and estimate['video_estimated_micros']==200000
    data={'expected_plan_revision':rev,'animation_mode':'cinematic','max_animated_seconds':6,
        'max_animation_cost_micros':200000,'animation_estimate_token':animation['estimate_token'],
        'resolution':'720p','max_cost':'0.2','approved_estimate_token':estimate['estimate_token'],'paid_confirmed':True}
    def submit(body):return client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json=body)
    assert submit({**data,'paid_confirmed':False}).status_code==400
    assert submit({**data,'max_cost':'0.1'}).status_code==400
    assert submit({**data,'approved_estimate_token':'a'*64}).status_code==400
    assert submit({**data,'max_animation_cost_micros':199999}).status_code in (400,409)
    assert submit({**data,'resolution':'preview'}).status_code==400
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','false')
    assert submit(data).status_code==403
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true')
    batch=client.post(f"/api/novels/{novel['id']}/batch-jobs",json={**data,'chapter_ids':[chapter['id']]})
    assert batch.status_code==403
    accepted=submit(data);assert accepted.status_code==202,accepted.text
    assert accepted.json()['estimate_micros']==200000
    assert client.post(f"/api/jobs/{accepted.json()['id']}/cancel").status_code==200


def test_approved_video_job_records_provider_receipt_without_network_or_render(client,monkeypatch,tmp_path):
    import io
    from pathlib import Path
    from PIL import Image
    from sqlalchemy import delete,select
    from backend.database.db import Session
    from backend.jobs import worker
    from backend.models import Job,ProviderAttempt
    from backend.services import paid_video
    for key,value in {'VIDEO_PROVIDER':'runpod_hailuo','MONTHLY_BUDGET_USD':'5',
        'RUNPOD_VIDEO_6S_MAX_COST_USD':'0.20','RUNPOD_VIDEO_10S_MAX_COST_USD':'0.40',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNPOD_API_KEY':'fixture'}.items():monkeypatch.setenv(key,value)
    novel=client.post('/api/novels',json={'title':'Synthetic end-to-end animation'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}";plan=client.post(path+'/analyze').json()
    plan['scenes'][0]['animation_prompt']='The gate opens';plan['scenes'][0]['animation_priority']=8
    assert client.put(path+'/plan',json=plan).status_code==200
    rev=client.get(path+'/plan-revisions').json()['current_revision']
    request={'mode':'cinematic','max_seconds':6,'max_cost_micros':200000,'expected_plan_revision':rev}
    animation=client.post(path+'/animation-estimate',json=request).json()
    quote=client.get(path+'/estimate',params={'animation_mode':'cinematic','max_animated_seconds':6,'max_animation_cost_micros':200000}).json()
    body={'expected_plan_revision':rev,'animation_mode':'cinematic','max_animated_seconds':6,'max_animation_cost_micros':200000,
        'animation_estimate_token':animation['estimate_token'],'resolution':'720p','max_cost':'0.2',
        'approved_estimate_token':quote['estimate_token'],'paid_confirmed':True}
    queued=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json=body)
    assert queued.status_code==202,queued.text
    job_id=queued.json()['id'];calls=[]
    class Provider:
        def generate(self,image,prompt,duration,output,check_cancel,*,authorize,remote_id,on_submitted,on_response):
            assert remote_id is None and authorize();calls.append('submitted');on_submitted('fixture-remote');on_response({'cost':0.19})
            Path(output).write_bytes(b'synthetic animation')
    monkeypatch.setattr(paid_video,'RunpodHailuoProvider',lambda:Provider())
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'synthetic speech'))
    monkeypatch.setattr(worker,'ensure_audio_cache_integrity',lambda *args:None)
    monkeypatch.setattr(worker,'duration',lambda path:1.0)
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'synthetic output'))
    image=io.BytesIO();Image.new('RGB',(64,64),'blue').save(image,format='PNG')
    class ImageProvider:
        def generate(self,prompt,output,check_cancel):output.write_bytes(image.getvalue())
    monkeypatch.setattr(worker,'image_provider',lambda settings:ImageProvider())
    try:
        assert worker.claim()==job_id;worker.execute(job_id)
        result=client.get(f'/api/jobs/{job_id}').json();assert result['status']=='completed',result['error']
        with Session() as db:
            attempt=db.scalar(select(ProviderAttempt).where(ProviderAttempt.job_id==job_id,ProviderAttempt.category=='video'))
            assert attempt and attempt.status=='confirmed' and attempt.confirmed_micros==190000
        assert calls==['submitted']
    finally:
        with Session() as db:
            db.execute(delete(ProviderAttempt).where(ProviderAttempt.job_id==job_id));db.get(Job,job_id).reserved_micros=0;db.commit()


def test_combined_paid_image_voice_video_budget_is_required(client,monkeypatch):
    import json
    from backend.providers import media
    settings={'VIDEO_PROVIDER':'runpod_hailuo','IMAGE_PROVIDER':'runpod','VOICE_PROVIDER':'elevenlabs',
        'MONTHLY_BUDGET_USD':'5','RUNPOD_VIDEO_6S_MAX_COST_USD':'0.20','RUNPOD_VIDEO_10S_MAX_COST_USD':'0.40',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNPOD_API_KEY':'fixture','RUNPOD_ENDPOINT_ID':'fixture-image',
        'RUNPOD_CHECKPOINT':'fixture.safetensors','RUNPOD_IMAGE_MAX_COST_USD':'0.05','ELEVENLABS_MODEL':'eleven_multilingual_v2',
        'ELEVENLABS_COST_PER_1000_CHARACTERS_USD':'0.20','ELEVENLABS_VOICE_MAP':json.dumps({name:f'voice-{i}' for i,name in enumerate(media.VOICES)})}
    for key,value in settings.items():monkeypatch.setenv(key,value)
    novel=client.post('/api/novels',json={'title':'Combined paid budget'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}";plan=client.post(path+'/analyze').json()
    plan['scenes'][0]['animation_prompt']='The gate opens';plan['scenes'][0]['animation_priority']=8
    assert client.put(path+'/plan',json=plan).status_code==200
    rev=client.get(path+'/plan-revisions').json()['current_revision']
    allocation=client.post(path+'/animation-estimate',json={'mode':'cinematic','max_seconds':6,'max_cost_micros':200000,'expected_plan_revision':rev}).json()
    params={'animation_mode':'cinematic','max_animated_seconds':6,'max_animation_cost_micros':200000}
    quote=client.get(path+'/estimate',params=params).json()
    total=quote['estimated_max_micros']+quote['voice_estimated_micros']+quote['video_estimated_micros']
    assert quote['estimated_paid_total_micros']==total and quote['voice_estimated_micros']>0 and total>250000
    data={'expected_plan_revision':rev,'animation_mode':'cinematic','max_animated_seconds':6,'max_animation_cost_micros':200000,
        'animation_estimate_token':allocation['estimate_token'],'resolution':'720p','max_cost':'0.25',
        'approved_estimate_token':quote['estimate_token'],'paid_confirmed':True}
    assert client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json=data).status_code==400
    data['max_cost']='1'
    accepted=client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json=data)
    assert accepted.status_code==202,accepted.text
    assert client.post(f"/api/jobs/{accepted.json()['id']}/cancel").status_code==200
