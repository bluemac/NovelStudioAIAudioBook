"""Exercise paid animation worker routing using synthetic assets and commands only."""
import io
import json
from pathlib import Path

import pytest
from PIL import Image

from backend.database.db import Session
from backend.jobs import worker
from backend.models import Job


@pytest.mark.parametrize('failed',[False,True])
@pytest.mark.parametrize('partial',[False,True])
@pytest.mark.parametrize('autopilot',[False,True])
def test_worker_paid_animation_is_accounted_and_never_silently_falls_back(client,monkeypatch,tmp_path,failed,partial,autopilot):
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true')
    novel=client.post('/api/novels',json={'title':'Synthetic animation'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}";plan=client.post(path+'/analyze').json()
    plan['scenes'][0]['animation_prompt']='The gate moves.'
    assert client.put(path+'/plan',json=plan).status_code==200
    queued=client.post(path+'/jobs',json={'resolution':'preview'})
    assert queued.status_code==202,queued.text
    job_id=queued.json()['id']
    with Session() as db:
        job=db.get(Job,job_id);job.approved_estimate_token='a'*64
        job.animation_snapshot=json.dumps({'settings':{'provider':'runpod_hailuo','price_6s_micros':200000,'price_10s_micros':400000},
            'mode':'cinematic','failure_policy':'fallback' if autopilot else 'fail','allocations':[{'scene_id':plan['scenes'][0]['timeline_id'],'allocated_seconds':6}]})
        db.commit()
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'synthetic speech'))
    monkeypatch.setattr(worker,'ensure_audio_cache_integrity',lambda *args:None)
    monkeypatch.setattr(worker,'duration',lambda path:6.0 if Path(path).name.startswith('video-') else (12.0 if partial else 1.0))
    commands=[]
    def fake_run(args):
        commands.append(args);Path(args[-1]).write_bytes(b'synthetic output')
    monkeypatch.setattr(worker,'run',fake_run)
    image=io.BytesIO();Image.new('RGB',(512,512),'blue').save(image,format='PNG')
    class ImageProvider:
        def generate(self,prompt,output,check_cancel):output.write_bytes(image.getvalue())
    monkeypatch.setattr(worker,'image_provider',lambda settings:ImageProvider())
    calls=[]
    def paid(*args):
        calls.append(args)
        assert args[3]==200000 and args[4]=='a'*64 and args[7]==6
        if failed:raise RuntimeError('synthetic timeout')
        Path(args[8]).write_bytes(b'synthetic video')
    monkeypatch.setattr(worker,'generate_paid_video',paid)
    assert worker.claim()==job_id;worker.execute(job_id)
    result=client.get(f'/api/jobs/{job_id}').json()
    assert result['status']==('failed' if failed and not autopilot else 'completed'),result['error']
    assert len(calls)==1
    if failed and autopilot:
        manifest=json.loads((tmp_path/'episodes'/str(job_id)/'timeline.json').read_text())
        assert manifest['scenes'][0]['animation']['status']=='economy_fallback'
    if not failed:
        manifest=json.loads((tmp_path/'episodes'/str(job_id)/'timeline.json').read_text())
        assert manifest['scenes'][0]['animation']['partial'] is partial
        filters=[argument for command in commands for argument in command if isinstance(argument,str) and 'tpad=stop_mode=clone' in argument]
        assert filters and ('stop_duration=12.150' in filters[0] if partial else 'stop_duration=1.150' in filters[0])


@pytest.mark.parametrize('fail_second',[False,True])
@pytest.mark.parametrize('invalid',[False,True])
@pytest.mark.parametrize('fail_frame',[False,True])
@pytest.mark.parametrize('legacy',[False,True])
def test_full_animation_generates_only_needed_approved_clips(client,monkeypatch,tmp_path,fail_second,invalid,fail_frame,legacy):
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true')
    novel=client.post('/api/novels',json={'title':'Synthetic multiple clips'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}";plan=client.post(path+'/analyze').json()
    plan['scenes'][0]['animation_prompt']='The gate moves.'
    assert client.put(path+'/plan',json=plan).status_code==200
    queued=client.post(path+'/jobs',json={'resolution':'preview'});assert queued.status_code==202
    job_id=queued.json()['id'];scene_id=plan['scenes'][0]['timeline_id']
    with Session() as db:
        job=db.get(Job,job_id);job.approved_estimate_token='a'*64
        job.animation_snapshot=json.dumps({'settings':{'provider':'runpod_hailuo','price_6s_micros':200000,'price_10s_micros':400000},
            'mode':'full','allocations':[{'scene_id':scene_id,'allocated_seconds':18,'continuation':None if legacy else 'previous_frame','clips':[6,10] if invalid else [6,6,6]}]})
        db.commit()
    monkeypatch.setattr(worker,'ROOT',tmp_path)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'synthetic speech'))
    monkeypatch.setattr(worker,'ensure_audio_cache_integrity',lambda *args:None)
    monkeypatch.setattr(worker,'duration',lambda path:6.0 if Path(path).name.startswith('video-') else 12.0)
    commands=[]
    def fake_run(args):
        commands.append(args)
        if fail_frame and '-sseof' in args: raise RuntimeError('synthetic frame failure')
        Path(args[-1]).write_bytes(image.getvalue() if '-sseof' in args else b'synthetic output')
    monkeypatch.setattr(worker,'run',fake_run)
    image=io.BytesIO();Image.new('RGB',(512,512),'blue').save(image,format='PNG')
    class ImageProvider:
        def generate(self,prompt,output,check_cancel):output.write_bytes(image.getvalue())
    monkeypatch.setattr(worker,'image_provider',lambda settings:ImageProvider())
    calls=[]
    def paid(*args):
        calls.append(args)
        if fail_second and len(calls)==2:raise RuntimeError('synthetic timeout')
        Path(args[8]).write_bytes(b'synthetic video')
    monkeypatch.setattr(worker,'generate_paid_video',paid)
    assert worker.claim()==job_id;worker.execute(job_id)
    result=client.get(f'/api/jobs/{job_id}').json()
    if invalid:
        assert result['status']=='failed' and not calls
        return
    if fail_frame and not legacy:
        assert result['status']=='failed' and len(calls)==1
        return
    assert result['status']==('failed' if fail_second else 'completed'),result['error']
    assert len(calls)==2 and calls[0][1]==f'scene:{scene_id}' and calls[1][1]==f'scene:{scene_id}:clip:1'
    if legacy:
        assert calls[1][5]==calls[0][5]
        assert not any('-sseof' in command for command in commands)
    else:
        assert Path(calls[1][5]).name.endswith('animation-frame-01.png')
        assert Path(calls[1][5]).read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
        assert any('-sseof' in command and command[-1].endswith('animation-frame-01.png') for command in commands)
    if not fail_second:
        manifest=json.loads((tmp_path/'episodes'/str(job_id)/'timeline.json').read_text())
        assert manifest['scenes'][0]['animation']['clip_count']==2
        assert not manifest['scenes'][0]['animation']['partial']
        assert any(any(isinstance(arg,str) and 'concat=n=2:v=1:a=0' in arg for arg in command) for command in commands)
