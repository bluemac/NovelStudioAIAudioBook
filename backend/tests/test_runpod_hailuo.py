"""Synthetic RunPod Hailuo contracts; no live provider or FFmpeg execution."""
import base64
import json
from pathlib import Path

import httpx
import pytest
from PIL import Image

from backend.providers.video.runpod_hailuo import RunpodHailuoProvider, safe_video_url


def source(path):
    Image.new('RGB',(320,320),'blue').save(path,format='PNG')
    return path


def test_runpod_duration_tolerance_accepts_small_padding_only(monkeypatch,tmp_path):
    from types import SimpleNamespace
    from backend.providers.video import local_http
    def result(seconds):
        return SimpleNamespace(stdout=json.dumps({'format':{'duration':str(seconds)},
            'streams':[{'codec_type':'video','width':1152,'height':768}]}))
    monkeypatch.setattr(local_http.subprocess,'run',lambda *args,**kwargs:result(10.125))
    local_http.probe_video(tmp_path/'clip.mp4',10,upper_tolerance=0.15)
    with pytest.raises(RuntimeError): local_http.probe_video(tmp_path/'clip.mp4',10)
    monkeypatch.setattr(local_http.subprocess,'run',lambda *args,**kwargs:result(10.2))
    with pytest.raises(RuntimeError): local_http.probe_video(tmp_path/'clip.mp4',10,upper_tolerance=0.15)


@pytest.mark.parametrize('asset_host',['video.runpod.ai','image.runpod.ai'])
@pytest.mark.parametrize('go_fast',[True,False])
def test_runpod_video_submits_once_polls_and_downloads_without_credentials(monkeypatch,tmp_path,asset_host,go_fast):
    from backend.providers.video import runpod_hailuo as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True)
    monkeypatch.setenv('RUNPOD_API_KEY','fixture-key')
    monkeypatch.setattr(module,'probe_video',lambda path,duration,**kwargs:None)
    original=httpx.Client;calls=[];submitted=[];responses=[];approved=[]
    def handler(request):
        calls.append(request)
        if request.url.path.endswith('/run'):
            payload=json.loads(request.content)['input'];assert payload['duration']==6;assert payload['go_fast'] is go_fast
            assert base64.b64decode(payload['image']).startswith(b'\x89PNG')
            return httpx.Response(200,json={'id':'remote-123'})
        if '/status/' in request.url.path:
            return httpx.Response(200,json={'status':'COMPLETED','output':{'result':f'https://{asset_host}/test/out.mp4?sig=private','cost':0.19}})
        assert request.url.host==asset_host and 'authorization' not in request.headers
        return httpx.Response(200,content=b'\x00\x00\x00\x18ftyp'+b'synthetic')
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    output=tmp_path/'out.mp4'
    RunpodHailuoProvider(go_fast=go_fast).generate(source(tmp_path/'source.png'),'A dragon moves',6,output,lambda:None,
        authorize=lambda:approved.append(True) or True,on_submitted=submitted.append,on_response=responses.append)
    assert output.read_bytes()[4:8]==b'ftyp' and submitted==['remote-123'] and approved==[True]
    assert responses==[{'cost':0.19}] and len(calls)==3


def test_video_resume_only_polls_and_rejects_unsafe_url(monkeypatch,tmp_path):
    from backend.providers.video import runpod_hailuo as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    original=httpx.Client;calls=[];responses=[]
    def handler(request):
        calls.append(request)
        assert request.method=='GET' and '/status/' in request.url.path
        return httpx.Response(200,json={'status':'COMPLETED','output':{'result':'http://127.0.0.1/secret','cost':0.2}})
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    with pytest.raises(RuntimeError,match='unsupported video location'):
        RunpodHailuoProvider().generate(tmp_path/'unused.png','motion',6,tmp_path/'out.mp4',lambda:None,remote_id='remote-1',on_response=responses.append)
    assert len(calls)==1 and responses==[{'cost':0.2}]
    assert not safe_video_url('https://video.runpod.ai.evil.example/out.mp4')
    assert not safe_video_url('https://video.runpod.ai:444/out.mp4')
    assert safe_video_url('https://image.runpod.ai/video/result.mp4')
    assert not safe_video_url('https://image.runpod.ai.evil.example/out.mp4')


def test_video_does_not_submit_without_approval_or_retry_timeout(monkeypatch,tmp_path):
    from backend.providers.video import runpod_hailuo as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    original=httpx.Client;calls=[]
    def handler(request):calls.append(request);raise httpx.ReadTimeout('fixture',request=request)
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    image=source(tmp_path/'source.png');provider=RunpodHailuoProvider()
    with pytest.raises(RuntimeError,match='not authorized'):
        provider.generate(image,'motion',6,tmp_path/'out.mp4',lambda:None,authorize=lambda:False,on_submitted=lambda x:None,on_response=lambda x:None)
    assert not calls
    with pytest.raises(httpx.ReadTimeout):
        provider.generate(image,'motion',6,tmp_path/'out.mp4',lambda:None,authorize=lambda:True,on_submitted=lambda x:None,on_response=lambda x:None)
    assert len(calls)==1


def test_video_never_overwrites_an_existing_output(monkeypatch,tmp_path):
    from backend.providers.video import runpod_hailuo as module
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True);monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    original=httpx.Client
    def handler(request):
        if '/status/' in request.url.path:return httpx.Response(200,json={'status':'COMPLETED','output':{'result':'https://video.runpod.ai/out.mp4','cost':0.19}})
        return httpx.Response(200,content=b'\x00\x00\x00\x18ftyp'+b'synthetic')
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    output=tmp_path/'existing.mp4';output.write_bytes(b'keep this file')
    with pytest.raises(FileExistsError):
        RunpodHailuoProvider().generate(tmp_path/'unused.png','motion',6,output,lambda:None,remote_id='remote-1',on_response=lambda _:None)
    assert output.read_bytes()==b'keep this file'


def test_progressive_take_directions_reach_simulated_runpod_requests(monkeypatch,tmp_path):
    from backend.providers.video import runpod_hailuo as module
    from backend.schemas import AnimationTake, Scene, Segment
    from backend.jobs.worker import motion_prompt_for_time
    monkeypatch.setattr(module,'paid_generation_enabled',lambda:True)
    monkeypatch.setenv('RUNPOD_API_KEY','fixture-key')
    monkeypatch.setattr(module,'probe_video',lambda *args,**kwargs:None)
    client=httpx.Client;payloads=[]
    def handler(request):
        if request.url.path.endswith('/run'):
            payloads.append(json.loads(request.content)['input'])
            return httpx.Response(200,json={'id':f'remote-{len(payloads)}'})
        if '/status/' in request.url.path:
            return httpx.Response(200,json={'status':'COMPLETED','output':{'result':'https://video.runpod.ai/out.mp4'}})
        return httpx.Response(200,content=b'\x00\x00\x00\x18ftyp'+b'synthetic')
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:client(transport=httpx.MockTransport(handler),**kwargs))
    segment=Segment(kind='narration',speaker='Narrator',text='The creature prepares. It roars.')
    scene=Scene(id='scene',chapter_id=1,description='A creature.',visual_prompt='A creature',animation_prompt='Wait.',segments=[segment],animation_takes=[
        AnimationTake(start=0,end=10,motion_prompt='Prepare.'),AnimationTake(start=10,end=16,motion_prompt='Roar.')])
    image=source(tmp_path/'image.png')
    for index,seconds in enumerate((10,6)):
        prompt=motion_prompt_for_time(scene,0 if index==0 else 10,clip_duration=seconds)
        RunpodHailuoProvider(go_fast=False).generate(image,prompt,seconds,tmp_path/f'out-{index}.mp4',lambda:None,
            authorize=lambda:True,on_submitted=lambda value:None,on_response=lambda value:None)
    assert [item['prompt'] for item in payloads]==['Prepare.','Roar.']
    assert [item['duration'] for item in payloads]==[10,6]
    assert all(item['go_fast'] is False for item in payloads)
