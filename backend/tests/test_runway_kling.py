"""Runway/Kling contract tests use synthetic HTTP only; no video is rendered."""
import base64
import json
from pathlib import Path
import httpx
import pytest
from PIL import Image
from backend.providers.video.runway_kling import RunwayKlingProvider,safe_output_url
from backend.services.costing.video import RunwayKlingSettings

TASK='17f20503-6c24-4c16-946b-35dbbce2af2f'
HOST='dnznrvs05pmza.cloudfront.net'

def settings():return RunwayKlingSettings(price_6s_micros=200000,price_10s_micros=400000)
def source(path):Image.new('RGB',(320,320),'blue').save(path,format='PNG');return path


def test_runway_submits_once_disables_audio_and_downloads_from_allowed_host(monkeypatch,tmp_path):
    from backend.providers.video import runway_kling as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('RUNWAYML_API_SECRET','fixture')
    probed=[];monkeypatch.setattr(module,'probe_video',lambda path,duration,require_silent=False:probed.append((duration,require_silent)))
    original=httpx.Client;calls=[];submitted=[];responses=[]
    def handler(request):
        calls.append(request)
        if request.url.path=='/v1/image_to_video':
            assert request.method=='POST' and request.headers['x-runway-version']=='2024-11-06'
            payload=json.loads(request.content);assert payload['model']=='kling3.0_pro' and payload['audio'] is False and payload['duration']==6
            assert base64.b64decode(payload['promptImage'].split(',')[1]).startswith(b'\x89PNG')
            return httpx.Response(200,json={'id':TASK})
        if request.url.path.startswith('/v1/tasks/'):
            return httpx.Response(200,json={'id':TASK,'status':'SUCCEEDED','output':[f'https://{HOST}/test.mp4?signature=private']})
        assert request.url.host==HOST and 'authorization' not in request.headers
        return httpx.Response(200,content=b'\0\0\0\x18ftyp'+b'synthetic')
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    output=tmp_path/'video.mp4'
    RunwayKlingProvider(settings()).generate(source(tmp_path/'image.png'),'A gate opens',6,output,lambda:None,
        authorize=lambda:True,on_submitted=submitted.append,on_response=responses.append)
    assert len(calls)==3 and submitted==[TASK] and responses==[{'cost':None}] and probed==[(6,True)]
    assert output.read_bytes()[4:8]==b'ftyp'


def test_runway_requires_approval_and_resume_never_resubmits(monkeypatch,tmp_path):
    from backend.providers.video import runway_kling as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('RUNWAYML_API_SECRET','fixture')
    original=httpx.Client;calls=[]
    def handler(request):
        calls.append(request)
        return httpx.Response(200,json={'id':TASK,'status':'SUCCEEDED','output':['http://127.0.0.1/private']})
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    provider=RunwayKlingProvider(settings());image=source(tmp_path/'image.png')
    with pytest.raises(RuntimeError,match='not authorized'):
        provider.generate(image,'motion',6,tmp_path/'denied.mp4',lambda:None,authorize=lambda:False,on_submitted=lambda _:None,on_response=lambda _:None)
    assert not calls
    with pytest.raises(RuntimeError,match='unsupported video location'):
        provider.generate(image,'motion',6,tmp_path/'resume.mp4',lambda:None,remote_id=TASK,on_response=lambda _:None)
    assert len(calls)==1 and calls[0].method=='GET'
    assert not safe_output_url(f'https://{HOST}.evil.example/out.mp4',HOST)
    assert not safe_output_url(f'https://{HOST}:444/out.mp4',HOST)


def test_runway_rejects_audio_stream_without_running_ffprobe(monkeypatch,tmp_path):
    from backend.providers.video import local_http
    class Result:stdout=json.dumps({'format':{'duration':'6'},'streams':[{'codec_type':'video','width':320,'height':320},{'codec_type':'audio'}]})
    monkeypatch.setattr(local_http.subprocess,'run',lambda *args,**kwargs:Result())
    with pytest.raises(RuntimeError,match='invalid or incorrectly timed'):
        local_http.probe_video(tmp_path/'fixture.mp4',6,require_silent=True)


def test_runway_resume_can_retrieve_from_new_configured_host_without_submission(monkeypatch,tmp_path):
    from backend.providers.video import runway_kling as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True)
    monkeypatch.setenv('RUNWAYML_API_SECRET','fixture')
    monkeypatch.setenv('RUNWAY_OUTPUT_HOST','new-output.cloudfront.net')
    monkeypatch.setattr(module,'probe_video',lambda *args,**kwargs:None)
    original=httpx.Client; calls=[]
    def handler(request):
        calls.append(request)
        if request.url.path.startswith('/v1/tasks/'):
            return httpx.Response(200,json={'id':TASK,'status':'SUCCEEDED','output':['https://new-output.cloudfront.net/output.mp4']})
        assert request.url.host=='new-output.cloudfront.net' and 'authorization' not in request.headers
        return httpx.Response(200,content=b'\0\0\0\x18ftyp'+b'synthetic')
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    RunwayKlingProvider(settings()).generate(source(tmp_path/'source.png'),'motion',6,tmp_path/'out.mp4',lambda:None,remote_id=TASK,on_response=lambda _:None)
    assert [request.method for request in calls]==['GET','GET']
    monkeypatch.setenv('RUNWAY_OUTPUT_HOST','127.0.0.1')
    with pytest.raises(ValueError):
        RunwayKlingProvider(settings()).generate(tmp_path/'source.png','motion',6,tmp_path/'bad.mp4',lambda:None,remote_id=TASK,on_response=lambda _:None)
    assert len(calls)==2


def configure(monkeypatch):
    for key,value in {'VIDEO_PROVIDER':'runway_kling','MONTHLY_BUDGET_USD':'5',
        'RUNWAY_VIDEO_6S_MAX_COST_USD':'0.20','RUNWAY_VIDEO_10S_MAX_COST_USD':'0.40',
        'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNWAYML_API_SECRET':'fixture'}.items():monkeypatch.setenv(key,value)


def approved_episode(client,monkeypatch):
    from uuid import uuid4
    configure(monkeypatch)
    novel=client.post('/api/novels',json={'title':'Runway video'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}";plan=client.post(path+'/analyze').json()
    plan['scenes'][0]['animation_prompt']='The gate opens';plan['scenes'][0]['animation_priority']=8
    assert client.put(path+'/plan',json=plan).status_code==200
    revision=client.get(path+'/plan-revisions').json()['current_revision']
    animation=client.post(path+'/animation-estimate',json={'mode':'cinematic','max_seconds':6,'max_cost_micros':200000,'expected_plan_revision':revision})
    assert animation.status_code==200,animation.text
    assert animation.json()['estimated_cost_micros']==200000 and animation.json()['generation_available']
    params={'animation_mode':'cinematic','max_animated_seconds':6,'max_animation_cost_micros':200000}
    estimate=client.get(path+'/estimate',params=params).json();assert estimate['paid_required'] and estimate['video_estimated_micros']==200000
    data={'expected_plan_revision':revision,'animation_mode':'cinematic','max_animated_seconds':6,'max_animation_cost_micros':200000,
        'animation_estimate_token':animation.json()['estimate_token'],'resolution':'720p','max_cost':'0.2',
        'approved_estimate_token':estimate['estimate_token'],'paid_confirmed':True}
    def submit(body):return client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json=body)
    assert submit({**data,'paid_confirmed':False}).status_code==400
    assert submit({**data,'max_cost':'0.1'}).status_code==400
    assert submit({**data,'resolution':'preview'}).status_code==400
    monkeypatch.setenv('RUNWAY_OUTPUT_HOST','another.cloudfront.net');assert submit(data).status_code==409
    monkeypatch.delenv('RUNWAY_OUTPUT_HOST',raising=False)
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','false');assert submit(data).status_code==403
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true')
    assert client.post(f"/api/novels/{novel['id']}/batch-jobs",json={**data,'chapter_ids':[chapter['id']]}).status_code==403
    accepted=submit(data);assert accepted.status_code==202,accepted.text
    return accepted.json()['id']


def test_runway_requires_combined_approval_and_snapshots_configuration(client,monkeypatch):
    import json
    from backend.database.db import Session
    from backend.models import Job
    job_id=approved_episode(client,monkeypatch)
    with Session() as db:
        job=db.get(Job,job_id);saved=json.loads(job.animation_snapshot)
        assert saved['settings']['provider']=='runway_kling' and saved['settings']['output_host']==HOST
        assert 'fixture' not in job.animation_snapshot
    assert client.get('/api/video/capabilities').json()['cinematic']['available']
    assert client.post(f'/api/jobs/{job_id}/cancel').status_code==200


def test_runway_approved_worker_uses_durable_attempt_without_rendering(client,monkeypatch,tmp_path):
    import io
    from sqlalchemy import select,delete
    from backend.database.db import Session
    from backend.jobs import worker
    from backend.models import Job,ProviderAttempt
    from backend.providers.video import runway_kling
    job_id=approved_episode(client,monkeypatch);calls=[]
    class Provider:
        def __init__(self,settings):assert settings.provider=='runway_kling'
        def generate(self,image,prompt,duration,output,check_cancel,*,authorize,remote_id,on_submitted,on_response):
            assert remote_id is None and authorize();calls.append((prompt,duration));on_submitted(TASK);on_response({'cost':None});Path(output).write_bytes(b'synthetic animation')
    monkeypatch.setattr(runway_kling,'RunwayKlingProvider',Provider)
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
            assert attempt and attempt.provider=='runway_kling' and attempt.status=='response_received' and attempt.remote_id==TASK
            assert attempt.confirmed_micros is None
        assert calls==[('The gate opens',6)]
    finally:
        with Session() as db:
            db.execute(delete(ProviderAttempt).where(ProviderAttempt.job_id==job_id));db.get(Job,job_id).reserved_micros=0;db.commit()


def test_runway_timeout_is_never_automatically_reposted(monkeypatch,tmp_path):
    from backend.providers.video import runway_kling as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('RUNWAYML_API_SECRET','fixture')
    original=httpx.Client;calls=[]
    def handler(request):calls.append(request);raise httpx.ReadTimeout('synthetic timeout',request=request)
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    with pytest.raises(httpx.ReadTimeout):
        RunwayKlingProvider(settings()).generate(source(tmp_path/'source.png'),'motion',6,tmp_path/'out.mp4',lambda:None,
            authorize=lambda:True,on_submitted=lambda _:None,on_response=lambda _:None)
    assert len(calls)==1 and calls[0].method=='POST'


def test_runway_cancellation_attempts_only_the_existing_task(monkeypatch,tmp_path):
    from backend.providers.video import runway_kling as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('RUNWAYML_API_SECRET','fixture')
    original=httpx.Client;calls=[];checks=[];submitted=[]
    def handler(request):
        calls.append(request)
        if request.method=='POST':return httpx.Response(200,json={'id':TASK})
        assert request.method=='DELETE' and request.url.path==f'/v1/tasks/{TASK}'
        return httpx.Response(204)
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    def cancel():
        checks.append(True)
        if len(checks)>1:raise InterruptedError('cancelled')
    with pytest.raises(InterruptedError):
        RunwayKlingProvider(settings()).generate(source(tmp_path/'source.png'),'motion',6,tmp_path/'out.mp4',cancel,
            authorize=lambda:True,on_submitted=submitted.append,on_response=lambda _:None)
    assert submitted==[TASK] and [request.method for request in calls]==['POST','DELETE']


def test_runway_output_host_configuration_rejects_non_cloudfront_hosts():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        RunwayKlingSettings(price_6s_micros=1,price_10s_micros=1,output_host='127.0.0.1')
    with pytest.raises(ValidationError):
        RunwayKlingSettings(price_6s_micros=1,price_10s_micros=1,output_host='example.com')


def test_runway_rejects_returned_audio_and_removes_output(monkeypatch,tmp_path):
    from backend.providers.video import runway_kling as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('RUNWAYML_API_SECRET','fixture')
    def reject(path,duration,require_silent=False):
        assert require_silent;raise RuntimeError('Synthetic audio stream rejected')
    monkeypatch.setattr(module,'probe_video',reject);original=httpx.Client
    def handler(request):
        if request.url.path=='/v1/image_to_video':return httpx.Response(200,json={'id':TASK})
        if request.url.path.startswith('/v1/tasks/'):return httpx.Response(200,json={'id':TASK,'status':'SUCCEEDED','output':[f'https://{HOST}/clip.mp4']})
        return httpx.Response(200,content=b'\0\0\0\x18ftyp'+b'synthetic')
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    output=tmp_path/'out.mp4'
    with pytest.raises(RuntimeError,match='audio stream rejected'):
        RunwayKlingProvider(settings()).generate(source(tmp_path/'image.png'),'motion',6,output,lambda:None,
            authorize=lambda:True,on_submitted=lambda _:None,on_response=lambda _:None)
    assert not output.exists()


def test_runway_opt_out_prevents_any_provider_request(monkeypatch,tmp_path):
    from backend.providers.video import runway_kling as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:False)
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:pytest.fail('Paid generation is disabled'))
    with pytest.raises(RuntimeError,match='disabled'):
        RunwayKlingProvider(settings()).generate(tmp_path/'image.png','motion',6,tmp_path/'out.mp4',lambda:None,
            authorize=lambda:True,on_submitted=lambda _:None,on_response=lambda _:None)


def test_runway_can_be_selected_without_exposing_credentials_or_calling_provider(client,monkeypatch):
    from backend.providers.video import runway_kling
    configure(monkeypatch)
    monkeypatch.setattr(runway_kling.httpx,'Client',lambda **kwargs:pytest.fail('Settings cannot call a provider'))
    try:
        current=client.get('/api/providers/preferences').json()
        result=client.put('/api/providers/preferences',json={'video':'runway_kling','expected_revision':current['revision']})
        assert result.status_code==200,result.text
        capability=client.get('/api/video/capabilities')
        assert capability.status_code==200 and capability.json()['cinematic']['available']
        assert any(item['id']=='runway_kling' and item['status']=='configured-unverified' for item in capability.json()['providers'])
        assert 'fixture' not in result.text+capability.text+client.get('/api/health').text
    finally:
        assert client.put('/api/providers/preferences',json={}).status_code==200


def test_runway_worker_never_reposts_an_uncertain_submission(client,monkeypatch,tmp_path):
    import io
    from sqlalchemy import select,delete
    from backend.database.db import Session
    from backend.jobs import worker
    from backend.models import Job,ProviderAttempt
    from backend.providers.video import runway_kling
    job_id=approved_episode(client,monkeypatch);calls=[]
    class Provider:
        def __init__(self,settings):pass
        def generate(self,image,prompt,duration,output,check_cancel,*,authorize,remote_id,on_submitted,on_response):
            assert remote_id is None and authorize();calls.append('submit');raise TimeoutError('synthetic timeout')
    monkeypatch.setattr(runway_kling,'RunwayKlingProvider',Provider);monkeypatch.setattr(worker,'ROOT',tmp_path)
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
        with Session() as db:
            attempt=db.scalar(select(ProviderAttempt).where(ProviderAttempt.job_id==job_id,ProviderAttempt.category=='video'))
            assert attempt and attempt.provider=='runway_kling' and attempt.status=='uncertain' and attempt.remote_id is None
        assert client.post(f'/api/jobs/{job_id}/retry').status_code==200
        assert worker.claim()==job_id;worker.execute(job_id)
        assert client.get(f'/api/jobs/{job_id}').json()['status']=='failed' and calls==['submit']
    finally:
        with Session() as db:
            db.execute(delete(ProviderAttempt).where(ProviderAttempt.job_id==job_id));db.get(Job,job_id).reserved_micros=0;db.commit()
