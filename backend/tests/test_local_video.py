import io
import json
from pathlib import Path

import httpx
import pytest
from PIL import Image
from backend.providers.video import local_http


def image(path):
    Image.new('RGB',(32,32),'navy').save(path,format='PNG')


def test_video_contract_validates_inputs_and_returns_probed_result(tmp_path, monkeypatch):
    source=tmp_path/'source.png';image(source)
    settings=local_http.LocalVideoSettings(url='http://localhost:8189',model_revision='test-v1')
    seen=[]
    original=httpx.Client
    def handler(request):
        seen.append(request)
        assert request.headers['accept-encoding']=='identity'
        assert b'forest' in request.content and b'0000000000' in request.content
        return httpx.Response(200, content=b'\x00\x00\x00\x18ftypisom'+b'fake-media')
    monkeypatch.setattr(local_http.httpx,'Client',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    probes=[];monkeypatch.setattr(local_http,'probe_video',lambda path,d:probes.append((path.read_bytes(),d)))
    output=tmp_path/'out.mp4'
    local_http.LocalHTTPVideoProvider(settings).generate(source,'forest',2,output,lambda:None,'0'*64)
    assert output.exists() and probes[0][1]==2 and len(seen)==1
    with pytest.raises(ValueError): local_http.LocalVideoSettings(url='http://example.com',model_revision='x')
    with pytest.raises(ValueError): local_http.LocalHTTPVideoProvider(settings).generate(source,'forest',2,output,lambda:None,'bad')


def test_invalid_video_is_not_saved(tmp_path,monkeypatch):
    source=tmp_path/'source.png';image(source)
    settings=local_http.LocalVideoSettings(url='http://localhost:1',model_revision='x')
    original=httpx.Client
    monkeypatch.setattr(local_http.httpx,'Client',lambda **kw:original(transport=httpx.MockTransport(lambda request:httpx.Response(200,content=b'not mp4')),**kw))
    with pytest.raises(RuntimeError): local_http.LocalHTTPVideoProvider(settings).generate(source,'x',1,tmp_path/'out.mp4',lambda:None,'0'*64)
    assert not (tmp_path/'out.mp4').exists()


def test_local_video_approval_is_bound_to_plan_and_settings(client,monkeypatch):
    from backend.database.db import Session
    from backend.models import Job
    monkeypatch.setenv('VIDEO_PROVIDER','local_http');monkeypatch.setenv('VIDEO_LOCAL_URL','http://localhost:8189');monkeypatch.setenv('VIDEO_LOCAL_MODEL_REVISION','v1')
    novel=client.post('/api/novels',json={'title':'Animation job'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";assert client.post(base+'/analyze').status_code==200
    request={'mode':'full','max_seconds':10,'expected_plan_revision':1}
    estimate=client.post(base+'/animation-estimate',json=request).json()
    assert estimate['generation_available']
    job_request={'animation_mode':'full','max_animated_seconds':10,'expected_plan_revision':1,'animation_estimate_token':estimate['estimate_token'],'max_images':1}
    monkeypatch.setenv('VIDEO_LOCAL_MODEL_REVISION','v2')
    assert client.post(base+'/jobs',json=job_request).status_code==409
    monkeypatch.setenv('VIDEO_LOCAL_MODEL_REVISION','v1')
    response=client.post(base+'/jobs',json=job_request);assert response.status_code==202,response.text
    assert 'animation_snapshot' not in response.json()
    with Session() as db:
        saved=json.loads(db.get(Job,response.json()['id']).animation_snapshot)
        assert saved['settings']['model_revision']=='v1' and saved['allocations']
    assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code==200


def test_lip_sync_contract_and_authorization(client,monkeypatch,tmp_path):
    from backend.providers.video import lip_sync
    monkeypatch.setenv('VIDEO_PROVIDER','local_http');monkeypatch.setenv('VIDEO_LOCAL_URL','http://localhost:8189');monkeypatch.setenv('VIDEO_LOCAL_MODEL_REVISION','v1')
    monkeypatch.setenv('LIP_SYNC_PROVIDER','local_http');monkeypatch.setenv('LIP_SYNC_LOCAL_URL','http://localhost:8190');monkeypatch.setenv('LIP_SYNC_MODEL_REVISION','s1')
    original=httpx.Client; requests=[]
    def handler(request):
        assert request.headers['accept-encoding']=='identity'
        requests.append(request);return httpx.Response(200,content=b'\x00\x00\x00\x18ftypisomfake')
    monkeypatch.setattr(lip_sync.httpx,'Client',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    monkeypatch.setattr(lip_sync,'probe_video',lambda path,d:None)
    video=tmp_path/'input.mp4';video.write_bytes(b'video');speech=tmp_path/'speech.wav';speech.write_bytes(b'voice')
    output=tmp_path/'output.mp4'
    lip_sync.LocalLipSyncProvider(lip_sync.configured_lip_sync()).synchronize(video,speech,1,output,lambda:None,'a'*64)
    assert output.exists() and len(requests)==1
    novel=client.post('/api/novels',json={'title':'Lip sync job'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";client.post(base+'/analyze')
    estimate=client.post(base+'/animation-estimate',json={'mode':'full','max_seconds':10,'expected_plan_revision':1}).json()
    job={'animation_mode':'full','max_animated_seconds':10,'expected_plan_revision':1,'animation_estimate_token':estimate['estimate_token'],'max_images':1,'lip_sync':True}
    assert client.post(base+'/jobs',json=job).status_code==400
    job['lip_sync_authorized']=True
    response=client.post(base+'/jobs',json=job);assert response.status_code==202,response.text
    from backend.database.db import Session
    from backend.models import Job
    with Session() as db:
        snapshot=json.loads(db.get(Job,response.json()['id']).animation_snapshot)
        assert snapshot['lip_sync']['authorized_by_user'] and snapshot['lip_sync']['settings']['model_revision']=='s1'
    client.post(f"/api/jobs/{response.json()['id']}/cancel")


@pytest.mark.parametrize('damage', ['none', 'animation_changed', 'animation_missing', 'lip_changed', 'lip_missing'])
def test_local_animation_and_lipsync_worker_with_mock_media(client,monkeypatch,tmp_path,damage):
    from backend.jobs import worker
    from backend.api import main as api
    monkeypatch.setenv('VIDEO_PROVIDER','local_http');monkeypatch.setenv('VIDEO_LOCAL_URL','http://localhost:8189');monkeypatch.setenv('VIDEO_LOCAL_MODEL_REVISION','v1')
    monkeypatch.setenv('LIP_SYNC_PROVIDER','local_http');monkeypatch.setenv('LIP_SYNC_LOCAL_URL','http://localhost:8190');monkeypatch.setenv('LIP_SYNC_MODEL_REVISION','s1')
    novel=client.post('/api/novels',json={'title':'Simulated animated job'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Wait,” Mira said.'}).json()
    base=f"/api/chapters/{chapter['id']}";plan=client.post(base+'/analyze').json()
    plan['scenes'][0]['segments']=[{'kind':'dialogue','speaker':'Mira','text':'Wait','emotion':'neutral'}]
    plan['scenes'][0]['target_duration']=4
    saved=client.put(base+'/plan-revisions',json={'expected_revision':1,'plan':plan});assert saved.status_code==200,saved.text
    estimate=client.post(base+'/animation-estimate',json={'mode':'full','max_seconds':10,'expected_plan_revision':2}).json()
    job={'animation_mode':'full','max_animated_seconds':10,'expected_plan_revision':2,'animation_estimate_token':estimate['estimate_token'],'max_images':1,'lip_sync':True,'lip_sync_authorized':True}
    response=client.post(base+'/jobs',json=job);assert response.status_code==202,response.text
    job_id=response.json()['id'];monkeypatch.setattr(worker,'ROOT',tmp_path);monkeypatch.setattr(api,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'duration',lambda path:4.0 if Path(path).name.startswith('scene-') else 1.0)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'simulated speech'))
    class FakeImage:
        def generate(self,prompt,output,check,**kwargs): image(output)
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    calls=[]
    def animate(self,pic,prompt,d,output,check,request_id): calls.append('video');output.write_bytes(b'animation')
    def sync(self,video,speech,d,output,check,request_id): calls.append('lip');output.write_bytes(b'synced')
    monkeypatch.setattr(worker.LocalHTTPVideoProvider,'generate',animate)
    monkeypatch.setattr(worker.LocalLipSyncProvider,'synchronize',sync)
    monkeypatch.setattr(worker,'probe_video',lambda path,d:None)
    failed={'once':False}
    def render(args):
        if '-c:v' in args and not failed['once']:
            failed['once']=True;raise RuntimeError('simulated render interruption')
        Path(args[-1]).write_bytes(b'simulated media')
    monkeypatch.setattr(worker,'run',render)
    assert worker.claim()==job_id;worker.execute(job_id)
    assert client.get(f'/api/jobs/{job_id}').json()['status']=='failed'
    assert calls==['video','lip']
    if damage=='none':
        # Simulate a crash after publishing validated clips but before marker cleanup.
        for cached in (tmp_path/'cache').glob('*.mp4'):
            if cached.name.startswith(('video-','lip-')): cached.with_suffix('.pending').write_text('pending')
    if damage != 'none':
        prefix='video-' if damage.startswith('animation') else 'lip-'
        cached=next((tmp_path/'cache').glob(prefix+'*.mp4'))
        if damage.endswith('missing'): cached.unlink()
        else: cached.write_bytes(b'altered but still probeable in this simulated test')
    assert client.post(f'/api/jobs/{job_id}/retry').status_code==200
    assert worker.claim()==job_id;worker.execute(job_id)
    assert client.get(f'/api/jobs/{job_id}').json()['status']=='completed'
    assert calls==['video','lip']
    if damage=='none': assert not list((tmp_path/'cache').glob('*.pending'))
    manifest=json.loads((tmp_path/'episodes'/str(job_id)/'timeline.json').read_text())
    result=manifest['scenes'][0]['animation']
    if damage.startswith('animation'):
        assert result['status']=='economy_fallback'
    elif damage.startswith('lip'):
        assert result['lip_sync']=='original_animation_fallback'
    else:
        assert result['lip_sync']=='local_http'


def test_video_probe_checks_duration_and_dimensions(monkeypatch,tmp_path):
    video=tmp_path/'video.mp4';video.write_bytes(b'x')
    class Result:
        stdout=json.dumps({'format':{'duration':'2.0'},'streams':[{'codec_type':'video','width':640,'height':360}]})
    monkeypatch.setattr(local_http.subprocess,'run',lambda *args,**kwargs:Result())
    local_http.probe_video(video,2)
    with pytest.raises(RuntimeError,match='incorrectly timed'): local_http.probe_video(video,1)
    Result.stdout=json.dumps({'format':{'duration':'2.0'},'streams':[{'codec_type':'video','width':10000,'height':360}]})
    with pytest.raises(RuntimeError): local_http.probe_video(video,2)


def test_video_probe_rejects_malformed_stream_metadata(monkeypatch, tmp_path):
    video = tmp_path / 'video.mp4'; video.write_bytes(b'x')
    class Result:
        stdout = json.dumps({'format': {'duration': '2'}, 'streams': ['not a stream']})
    monkeypatch.setattr(local_http.subprocess, 'run', lambda *args, **kwargs: Result())
    with pytest.raises(RuntimeError, match='invalid or incorrectly timed'):
        local_http.probe_video(video, 2)


def test_video_rejects_oversized_source_without_reading_whole_file(monkeypatch, tmp_path):
    source = tmp_path / 'source.png'
    source.write_bytes(b'123456789')
    monkeypatch.setattr(local_http, 'MAX_IMAGE_BYTES', 8)
    with pytest.raises(ValueError, match='too large'):
        local_http.validate_image(source)


def test_video_and_lipsync_refuse_to_overwrite_inputs(monkeypatch, tmp_path):
    from backend.providers.video.lip_sync import LocalLipSyncProvider, LocalLipSyncSettings
    source = tmp_path / 'source.png'; image(source)
    settings = local_http.LocalVideoSettings(url='http://localhost:8189', model_revision='v1')
    with pytest.raises(ValueError, match='output must differ'):
        local_http.LocalHTTPVideoProvider(settings).generate(source, '', 1, source, lambda: None, 'a'*64)
    speech = tmp_path / 'speech.wav'; speech.write_bytes(b'speech')
    sync = LocalLipSyncProvider(LocalLipSyncSettings(url='http://localhost:8190', model_revision='v1'))
    with pytest.raises(ValueError, match='output must differ'):
        sync.synchronize(source, speech, 1, source, lambda: None, 'a'*64)
    speech.write_bytes(b'')
    with pytest.raises(ValueError, match='nonempty'):
        sync.synchronize(source, speech, 1, tmp_path/'out.mp4', lambda: None, 'a'*64)


def test_svd_failed_probe_removes_partial_output(monkeypatch, tmp_path):
    from backend.providers.video import comfy_svd
    frames = [Image.new('RGB', (8, 8), color) for color in ('red', 'blue')]
    payload = io.BytesIO()
    frames[0].save(payload, format='WEBP', save_all=True, append_images=frames[1:], duration=100, loop=0)
    output = tmp_path / 'output.mp4'
    class Process:
        returncode = 0
        def __init__(self, args, **kwargs): output.write_bytes(b'partial')
        def communicate(self, timeout=None): return b'', b''
        def poll(self): return 0
    monkeypatch.setattr(comfy_svd.subprocess, 'Popen', Process)
    def fail_probe(*args): raise RuntimeError('invalid media')
    monkeypatch.setattr(comfy_svd, 'probe_video', fail_probe)
    settings = comfy_svd.ComfySVDSettings(url='http://localhost:8188', model_revision='v1', checkpoint='svd')
    with pytest.raises(RuntimeError, match='invalid media'):
        comfy_svd.ComfySVDProvider(settings).convert(payload.getvalue(), output, 1, lambda: None)
    assert not output.exists()


@pytest.mark.parametrize('metadata', [
    {'filename': '../scene.webp', 'type': 'output'},
    {'filename': 'scene.webp', 'subfolder': '../private', 'type': 'output'},
    {'filename': 'scene.webp', 'subfolder': 'foo\\..', 'type': 'output'},
    {'filename': 'scene.webp', 'type': 'input'},
    {'filename': 123, 'type': 'output'},
])
def test_svd_rejects_unsafe_output_locations(metadata):
    from backend.providers.video.comfy_svd import safe_view_params
    with pytest.raises(RuntimeError, match='output location'):
        safe_view_params(metadata)


def test_svd_accepts_nested_output_location():
    from backend.providers.video.comfy_svd import safe_view_params
    assert safe_view_params({'filename': 'scene.webp', 'subfolder': 'shots/one'}) == {
        'filename': 'scene.webp', 'subfolder': 'shots/one', 'type': 'output'}


def test_comfy_svd_submits_fixed_workflow_and_polls_without_network(monkeypatch,tmp_path):
    from backend.providers.video import comfy_svd
    settings=comfy_svd.ComfySVDSettings(url='http://localhost:8188',model_revision='v1',checkpoint='svd.safetensors')
    source=tmp_path/'source.png';image(source)
    original=httpx.Client;calls=[]
    def handler(request):
        calls.append(request.url.path)
        if request.url.path=='/upload/image':
            import hashlib
            return httpx.Response(200,json={'name':'novelstudio-'+hashlib.sha256(source.read_bytes()).hexdigest()+'.png','type':'input','subfolder':''})
        if request.url.path=='/prompt':
            workflow=json.loads(request.content)['prompt']
            assert workflow['1']['inputs']['ckpt_name']=='svd.safetensors'
            assert workflow['3']['inputs']['video_frames']==12
            assert workflow['7']['class_type']=='SaveAnimatedWEBP'
            return httpx.Response(200,json={'prompt_id':'local-1'})
        if request.url.path=='/history/local-1':
            return httpx.Response(200,json={'local-1':{'outputs':{'7':{'images':[{'filename':'scene.webp','type':'output'}]}}}})
        if request.url.path=='/view': return httpx.Response(200,content=b'simulated webp')
        raise AssertionError(request.url.path)
    monkeypatch.setattr(comfy_svd.httpx,'Client',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    monkeypatch.setattr(comfy_svd.ComfySVDProvider,'convert',lambda self,data,output,seconds,check:output.write_bytes(data))
    output=tmp_path/'animation.mp4'
    comfy_svd.ComfySVDProvider(settings).generate(source,'not used by SVD',2,output,lambda:None,'a'*64)
    assert calls==['/upload/image','/prompt','/history/local-1','/view'] and output.read_bytes()==b'simulated webp'
    with pytest.raises(ValueError): comfy_svd.ComfySVDSettings(url='http://example.com',model_revision='v1',checkpoint='x')


def test_measured_scene_over_limit_uses_still_image(client,monkeypatch,tmp_path):
    from backend.jobs import worker
    from backend.api import main as api
    monkeypatch.setenv('VIDEO_PROVIDER','local_http');monkeypatch.setenv('VIDEO_LOCAL_URL','http://localhost:8189');monkeypatch.setenv('VIDEO_LOCAL_MODEL_REVISION','v1')
    novel=client.post('/api/novels',json={'title':'Animation measured limit'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";client.post(base+'/analyze')
    estimate=client.post(base+'/animation-estimate',json={'mode':'full','max_seconds':1,'expected_plan_revision':1}).json()
    assert estimate['estimated_seconds'] <= 1
    response=client.post(base+'/jobs',json={'animation_mode':'full','max_animated_seconds':1,'expected_plan_revision':1,'animation_estimate_token':estimate['estimate_token'],'max_images':1})
    assert response.status_code==202,response.text
    job_id=response.json()['id'];monkeypatch.setattr(worker,'ROOT',tmp_path);monkeypatch.setattr(api,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'duration',lambda path:4.0 if Path(path).name.startswith('scene-') else 1.0)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'simulated speech'))
    class FakeImage:
        def generate(self,prompt,output,check,**kwargs): image(output)
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    monkeypatch.setattr(worker.LocalHTTPVideoProvider,'generate',lambda *args,**kwargs:pytest.fail('Exceeded allocation must never submit'))
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'simulated media'))
    assert worker.claim()==job_id;worker.execute(job_id)
    assert client.get(f'/api/jobs/{job_id}').json()['status']=='completed'
    manifest=json.loads((tmp_path/'episodes'/str(job_id)/'timeline.json').read_text())
    assert manifest['scenes'][0]['animation']['status']=='economy_fallback'


@pytest.mark.parametrize('failure', [httpx.ReadTimeout('uncertain'), TypeError('private-provider-payload')])
def test_uncertain_animation_is_not_resubmitted_on_retry(client,monkeypatch,tmp_path,caplog,failure):
    from backend.jobs import worker
    from backend.api import main as api
    monkeypatch.setenv('VIDEO_PROVIDER','local_http');monkeypatch.setenv('VIDEO_LOCAL_URL','http://localhost:8189');monkeypatch.setenv('VIDEO_LOCAL_MODEL_REVISION','v1')
    novel=client.post('/api/novels',json={'title':'Uncertain animation'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    base=f"/api/chapters/{chapter['id']}";plan=client.post(base+'/analyze').json();plan['scenes'][0]['target_duration']=4
    assert client.put(base+'/plan-revisions',json={'expected_revision':1,'plan':plan}).status_code==200
    estimate=client.post(base+'/animation-estimate',json={'mode':'full','max_seconds':4,'expected_plan_revision':2}).json()
    response=client.post(base+'/jobs',json={'animation_mode':'full','max_animated_seconds':4,'expected_plan_revision':2,'animation_estimate_token':estimate['estimate_token'],'max_images':1})
    assert response.status_code==202;job_id=response.json()['id']
    monkeypatch.setattr(worker,'ROOT',tmp_path);monkeypatch.setattr(api,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'duration',lambda path:4.0 if Path(path).name.startswith('scene-') else 1.0)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'simulated speech'))
    class FakeImage:
        def generate(self,prompt,output,check,**kwargs): image(output)
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    assembly_failed=[False]
    def fake_run(args):
        if '-c:v' in args and not assembly_failed[0]:
            assembly_failed[0]=True
            raise RuntimeError('Simulated render failure after animation fallback')
        Path(args[-1]).write_bytes(b'simulated media')
    monkeypatch.setattr(worker,'run',fake_run)
    submissions=[]
    def fail_after_submit(*args,**kwargs): submissions.append(True);raise failure
    monkeypatch.setattr(worker.LocalHTTPVideoProvider,'generate',fail_after_submit)
    assert worker.claim()==job_id;worker.execute(job_id)
    assert client.get(f'/api/jobs/{job_id}').json()['status']=='failed'
    assert client.post(f'/api/jobs/{job_id}/retry').status_code==200
    assert worker.claim()==job_id;worker.execute(job_id)
    state=client.get(f'/api/jobs/{job_id}').json()
    assert state['status']=='completed', state['error']
    manifest=json.loads((tmp_path/'episodes'/str(job_id)/'timeline.json').read_text())
    assert manifest['scenes'][0]['animation']['status']=='economy_fallback'
    assert len(submissions)==1
    assert 'private-provider-payload' not in caplog.text


@pytest.mark.parametrize('cancel_kind', ['video','lip_sync'])
def test_cancellation_before_animation_slot_keeps_retry_available(client,monkeypatch,tmp_path,cancel_kind):
    from contextlib import contextmanager
    from backend.jobs import worker
    from backend.api import main as api
    monkeypatch.setenv('VIDEO_PROVIDER','local_http');monkeypatch.setenv('VIDEO_LOCAL_URL','http://localhost:8189');monkeypatch.setenv('VIDEO_LOCAL_MODEL_REVISION','v1')
    monkeypatch.setenv('LIP_SYNC_PROVIDER','local_http');monkeypatch.setenv('LIP_SYNC_LOCAL_URL','http://localhost:8190');monkeypatch.setenv('LIP_SYNC_MODEL_REVISION','s1')
    novel=client.post('/api/novels',json={'title':'Cancel before animation slot'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Wait,” Mira said.'}).json()
    base=f"/api/chapters/{chapter['id']}";plan=client.post(base+'/analyze').json()
    plan['scenes'][0]['segments']=[{'kind':'dialogue','speaker':'Mira','text':'Wait','emotion':'neutral'}]
    plan['scenes'][0]['target_duration']=4
    assert client.put(base+'/plan-revisions',json={'expected_revision':1,'plan':plan}).status_code==200
    estimate=client.post(base+'/animation-estimate',json={'mode':'full','max_seconds':10,'expected_plan_revision':2}).json()
    payload={'animation_mode':'full','max_animated_seconds':10,'expected_plan_revision':2,'animation_estimate_token':estimate['estimate_token'],'max_images':1,'lip_sync':True,'lip_sync_authorized':True}
    job=client.post(base+'/jobs',json=payload).json();job_id=job['id']
    monkeypatch.setattr(worker,'ROOT',tmp_path);monkeypatch.setattr(api,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'duration',lambda path:4.0 if Path(path).name.startswith('scene-') else 1.0)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'simulated speech'))
    class FakeImage:
        def generate(self,prompt,output,check,**kwargs):image(output)
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    calls=[]
    def animate(self,pic,prompt,d,output,check,request_id):calls.append('video');output.write_bytes(b'animation')
    def sync(self,video,speech,d,output,check,request_id):calls.append('lip');output.write_bytes(b'synced')
    monkeypatch.setattr(worker.LocalHTTPVideoProvider,'generate',animate)
    monkeypatch.setattr(worker.LocalLipSyncProvider,'synchronize',sync)
    monkeypatch.setattr(worker,'probe_video',lambda path,d:None)
    monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'simulated media'))
    original_slot=worker.provider_slot
    @contextmanager
    def interrupted(kind,check):
        if kind==cancel_kind:raise InterruptedError('Cancelled by user')
        with original_slot(kind,check):yield
    monkeypatch.setattr(worker,'provider_slot',interrupted)
    assert worker.claim()==job_id;worker.execute(job_id)
    assert client.get(f'/api/jobs/{job_id}').json()['status']=='cancelled'
    prefix='video-' if cancel_kind=='video' else 'lip-'
    assert not list((tmp_path/'cache').glob(prefix+'*.pending'))
    monkeypatch.setattr(worker,'provider_slot',original_slot)
    assert client.post(f'/api/jobs/{job_id}/retry').status_code==200
    assert worker.claim()==job_id;worker.execute(job_id)
    assert client.get(f'/api/jobs/{job_id}').json()['status']=='completed'
    assert calls.count('video')==1 and calls.count('lip')==1
