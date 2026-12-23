"""Local provider contract and selective regeneration; no server or FFmpeg runs."""
import io
import json
import wave
from pathlib import Path
from uuid import uuid4
import httpx
import pytest
from backend.providers.sound.local_http import LocalSoundRecipe, LocalHTTPSoundProvider, generate_cached
from backend.database.db import Session
from backend.models import Job


def wav_bytes(seed=0, duration=.5):
    output=io.BytesIO()
    with wave.open(output,'wb') as wav:
        wav.setparams((1,2,8000,0,'NONE','not compressed'))
        wav.writeframes((seed%32768).to_bytes(2,'little',signed=True)*round(duration*8000))
    return output.getvalue()


def test_url_restriction_and_wav_contract():
    for url in ('https://example.com', 'http://example.com', 'http://user:secret@localhost:8080', 'http://localhost:8080/path'):
        with pytest.raises(ValueError): LocalSoundRecipe(url=url,model_revision='1',prompt='rain',duration=.5,seed=1)
    recipe=LocalSoundRecipe(url='http://127.0.0.1:9000',model_revision='1',prompt='rain',duration=.5,seed=1)
    assert recipe.url=='http://127.0.0.1:9000'


def test_http_provider_and_cache_using_mock_transport(monkeypatch,tmp_path):
    from backend.providers.sound import local_http
    calls=[]
    def respond(request):
        calls.append(request)
        assert json.loads(request.content)=={'prompt':'rain','duration':.5,'seed':1}
        return httpx.Response(200,content=wav_bytes(1))
    transport=httpx.MockTransport(respond)
    original=httpx.Client
    monkeypatch.setattr(local_http.httpx,'Client',lambda **kwargs: original(transport=transport, **kwargs))
    monkeypatch.setattr(local_http,'ROOT',tmp_path)
    recipe=LocalSoundRecipe(url='http://localhost:9000',model_revision='model-1',prompt='rain',duration=.5,seed=1)
    path=generate_cached(3,recipe,'test',lambda:None)
    assert (tmp_path/path).read_bytes()==wav_bytes(1)
    assert generate_cached(3,recipe,'test',lambda:None)==path and len(calls)==1
    with pytest.raises(RuntimeError): local_http.validate_wav(b'not a wave',.5)
    with pytest.raises(RuntimeError): local_http.validate_wav(wav_bytes(1,2),.5)


def test_sound_provider_rejects_compressed_transfer_before_reading(monkeypatch):
    from backend.providers.sound import local_http
    original=httpx.Client
    class Body(httpx.SyncByteStream):
        def __iter__(self): pytest.fail('Compressed response body must not be read')
    def respond(request):
        assert request.headers['accept-encoding']=='identity'
        return httpx.Response(200,headers={'content-encoding':'gzip'},stream=Body())
    monkeypatch.setattr(local_http.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(respond),**kwargs))
    recipe=LocalSoundRecipe(url='http://localhost:9000',model_revision='v1',prompt='rain',duration=.5,seed=1)
    with pytest.raises(RuntimeError,match='uncompressed HTTP'):
        LocalHTTPSoundProvider().generate(recipe,lambda:None)


def test_local_provider_unavailable_and_selective_retry(client,monkeypatch):
    from backend.providers.sound import local_http
    from backend.jobs import worker
    from backend.database.db import ROOT
    monkeypatch.delenv('SOUND_LOCAL_URL',raising=False); monkeypatch.delenv('SOUND_LOCAL_MODEL_REVISION',raising=False)
    novel=client.post('/api/novels',json={'title':'Local sound retry'}).json()
    create=f"/api/novels/{novel['id']}/sounds/generate-local"
    payload={'name':'Rain','prompt':'Rain on stone','duration':.5,'seed':3}
    assert client.post(create,json=payload).status_code==503
    assert client.get('/api/sound-provider').json()['available'] is False
    monkeypatch.setenv('SOUND_LOCAL_URL','http://localhost:9911');monkeypatch.setenv('SOUND_LOCAL_MODEL_REVISION','test-v1')
    calls=[]
    def generate(self,recipe,check):
        check(); calls.append(recipe.seed); return wav_bytes(recipe.seed,recipe.duration)
    monkeypatch.setattr(local_http.LocalHTTPSoundProvider,'generate',generate)
    source=client.post(create,json=payload);assert source.status_code==201,source.text
    sound=source.json(); assert sound['source_type']=='local_http' and calls==[3]
    notes={'creator':'Local artist','source_description':'Authorized generator','license_description':'User permission','attribution':'Credit artist'}
    assert client.put(f"/api/novels/{novel['id']}/sounds/{sound['id']}/metadata",json=notes).status_code==200
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'Rain fell.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    cue1,cue2=str(uuid4()),str(uuid4())
    plan['scenes'][0]['segments'].append({'id':str(uuid4()),'kind':'narration','speaker':'Narrator','text':'A second sentence.','emotion':'neutral'})
    plan['scenes'][0]['sound_cues']=[{'id':cue1,'asset_id':sound['id'],'offset':0},{'id':cue2,'asset_id':sound['id'],'offset':0}]
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    url=f"/api/chapters/{chapter['id']}/jobs"
    speech_calls=[]
    def speech(text,voice,path,*args): speech_calls.append(text);Path(path).write_bytes(b'speech')
    monkeypatch.setattr(worker.media,'speech',speech)
    monkeypatch.setattr(worker,'duration',lambda path:4.0 if Path(path).name.startswith('scene-') else 1.0)
    class FakeImage:
        def generate(self,prompt,output,check): check(); output.write_bytes(b'image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    failed=[False]; should_fail=[False]
    def fake_run(args):
        if '-c:v' in args and should_fail[0] and not failed[0]: failed[0]=True; raise RuntimeError('Simulated assembly failure')
        Path(args[-1]).write_bytes(b'media')
    monkeypatch.setattr(worker,'run',fake_run)
    original=client.post(url,json={'resolution':'preview'}).json()
    assert worker.claim()==original['id'];worker.execute(original['id'])
    assert client.get(f"/api/jobs/{original['id']}").json()['status']=='completed'
    manifest=json.loads((ROOT/'episodes'/str(original['id'])/'timeline.json').read_text())
    assert manifest['sound_asset_metadata'][str(sound['id'])]['attribution']=='Credit artist'
    original_path=ROOT/'episodes'/str(original['id'])/'episode.mp4'; original_bytes=original_path.read_bytes()
    assert len(speech_calls)==2
    job=client.post(url,json={'resolution':'preview','regenerate_sound_ids':[cue1],'regenerate_speech_ids':[plan['scenes'][0]['segments'][0]['id']]}).json()
    with Session() as db:
        snapshot=json.loads(db.get(Job,job['id']).regenerated_sounds)
        assert list(snapshot)==[cue1] and snapshot[cue1]['model_revision']=='test-v1'
    should_fail[0]=True
    assert worker.claim()==job['id'];worker.execute(job['id'])
    assert client.get(f"/api/jobs/{job['id']}").json()['status']=='failed'
    assert len(calls)==2 and calls[1]!=3
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code==200
    assert worker.claim()==job['id'];worker.execute(job['id'])
    status=client.get(f"/api/jobs/{job['id']}").json();assert status['status']=='completed',status['error']
    assert len(calls)==2 and len(speech_calls)==3
    assert original_path.read_bytes()==original_bytes
    manifest=json.loads((ROOT/'episodes'/str(job['id'])/'timeline.json').read_text())
    cues=manifest['scenes'][0]['sound_cues'];assert cues[0]['regenerated'] is True and cues[1]['regenerated'] is False
    assert cues[0]['generation']['provider']=='local-http-v1' and cues[0]['generation']['seed']==calls[1]
    assert 'url' not in cues[0]['generation'] and cues[1]['generation'] is None
    assert client.get(f"/api/sounds/{sound['id']}/file").content==wav_bytes(3)


def test_same_local_sound_cache_key_is_generated_once_under_concurrency(monkeypatch,tmp_path):
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor
    from backend.providers.sound import local_http
    monkeypatch.setattr(local_http,'ROOT',tmp_path)
    recipe=LocalSoundRecipe(url='http://localhost:9000',model_revision='v1',prompt='rain',duration=.5,seed=7)
    starts=[];entered=threading.Event()
    class Provider:
        def generate(self,recipe,check):
            starts.append(1);entered.set();time.sleep(.3);return wav_bytes(recipe.seed,recipe.duration)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(generate_cached,1,recipe,'shared',lambda:None,Provider())
        assert entered.wait(2)
        second=pool.submit(generate_cached,1,recipe,'shared',lambda:None,Provider())
        assert first.result()==second.result()
    assert len(starts)==1


def test_waiting_for_sound_cache_lock_observes_cancellation(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from backend.jobs.locks import cross_process_cache_lock
    path=tmp_path/'lock'
    def cancel(): raise InterruptedError('Cancelled by user')
    with cross_process_cache_lock(path):
        with ThreadPoolExecutor(max_workers=1) as pool:
            result=pool.submit(lambda: cross_process_cache_lock(path,cancel).__enter__())
            with pytest.raises(InterruptedError): result.result()


def test_sound_cache_lock_coordinates_separate_processes(tmp_path):
    import os
    import subprocess
    import sys
    import time
    marker=tmp_path/'calls'
    script='''\
import io, os, time, wave
from pathlib import Path
from backend.providers.sound.local_http import LocalSoundRecipe, generate_cached
class Provider:
    def generate(self, recipe, check):
        with Path(os.environ['TEST_SOUND_CALLS']).open('a') as marker: marker.write('call\\n')
        time.sleep(1)
        output=io.BytesIO()
        with wave.open(output,'wb') as wav:
            wav.setparams((1,2,8000,0,'NONE','not compressed')); wav.writeframes(b'\\0\\0'*4000)
        return output.getvalue()
recipe=LocalSoundRecipe(url='http://localhost:9000',model_revision='v1',prompt='rain',duration=.5,seed=1)
generate_cached(1,recipe,'shared',lambda:None,Provider())
'''
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'TEST_SOUND_CALLS':str(marker)}
    first=subprocess.Popen([sys.executable,'-c',script],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    second=None
    try:
        deadline=time.monotonic()+10
        while not marker.exists() and first.poll() is None and time.monotonic()<deadline: time.sleep(.05)
        assert marker.exists(), 'First simulated provider did not start'
        second=subprocess.Popen([sys.executable,'-c',script],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        first_out,first_err=first.communicate(timeout=15)
        second_out,second_err=second.communicate(timeout=15)
        assert first.returncode==0,first_err.decode(errors='replace')
        assert second.returncode==0,second_err.decode(errors='replace')
        assert marker.read_text().splitlines()==['call']
    finally:
        for process in (first,second):
            if process is not None and process.poll() is None: process.kill();process.wait(timeout=5)


def test_uncertain_sound_submission_is_not_resubmitted(monkeypatch,tmp_path):
    from backend.providers.sound import local_http
    monkeypatch.setattr(local_http,'ROOT',tmp_path)
    recipe=LocalSoundRecipe(url='http://localhost:9000',model_revision='v1',prompt='rain',duration=.5,seed=2)
    calls=[]
    class Provider:
        def generate(self,recipe,check):
            calls.append(recipe.seed)
            if recipe.seed==2: raise RuntimeError('simulated uncertain response')
            return wav_bytes(recipe.seed,recipe.duration)
    with pytest.raises(RuntimeError,match='simulated uncertain'): generate_cached(1,recipe,'library',lambda:None,Provider())
    with pytest.raises(local_http.SoundSubmissionUncertain,match='unknown outcome'):
        generate_cached(1,recipe,'library',lambda:None,Provider())
    assert calls==[2]
    replacement=recipe.model_copy(update={'seed':3})
    assert (tmp_path/generate_cached(1,replacement,'library',lambda:None,Provider())).is_file()
    assert calls==[2,3]


def test_uncertain_sound_api_retry_explains_recovery_without_leaking_provider_error(client,monkeypatch,tmp_path):
    from backend.providers.sound import local_http
    monkeypatch.setattr(local_http,'ROOT',tmp_path)
    monkeypatch.setenv('SOUND_LOCAL_URL','http://localhost:9911');monkeypatch.setenv('SOUND_LOCAL_MODEL_REVISION','test-v1')
    calls=[]
    def fail(self,recipe,check): calls.append(1);raise RuntimeError('private-provider-payload')
    monkeypatch.setattr(local_http.LocalHTTPSoundProvider,'generate',fail)
    novel=client.post('/api/novels',json={'title':'Uncertain sound'}).json()
    url=f"/api/novels/{novel['id']}/sounds/generate-local"
    payload={'name':'Rain','prompt':'Rain on stone','duration':.5,'seed':3}
    first=client.post(url,json=payload);second=client.post(url,json=payload)
    assert first.status_code==503 and second.status_code==409
    assert 'unknown outcome' in second.text and 'private-provider-payload' not in first.text+second.text
    assert calls==[1]


@pytest.mark.parametrize('damage', ['changed', 'missing'])
def test_sound_cache_damage_requires_explicit_new_seed(monkeypatch, tmp_path, damage):
    from backend.providers.sound import local_http
    monkeypatch.setattr(local_http, 'ROOT', tmp_path)
    recipe=LocalSoundRecipe(url='http://localhost:9000',model_revision='v1',prompt='rain',duration=.5,seed=2)
    calls=[]
    class Provider:
        def generate(self, recipe, check):
            calls.append(recipe.seed)
            return wav_bytes(recipe.seed, recipe.duration)
    path=tmp_path/generate_cached(1,recipe,'library',lambda:None,Provider())
    if damage == 'changed': path.write_bytes(wav_bytes(3,recipe.duration))
    else: path.unlink()
    with pytest.raises(local_http.SoundCacheDamaged,match='different seed'):
        generate_cached(1,recipe,'library',lambda:None,Provider())
    assert calls == [2]
    replacement=recipe.model_copy(update={'seed':3})
    assert (tmp_path/generate_cached(1,replacement,'library',lambda:None,Provider())).is_file()
    assert calls == [2,3]


def test_sound_cache_damage_api_reports_safe_recovery(client, monkeypatch, tmp_path):
    from backend.providers.sound import local_http
    monkeypatch.setattr(local_http, 'ROOT', tmp_path)
    monkeypatch.setenv('SOUND_LOCAL_URL','http://localhost:9911')
    monkeypatch.setenv('SOUND_LOCAL_MODEL_REVISION','test-v1')
    calls=[]
    def generate(self, recipe, check):
        calls.append(recipe.seed)
        return wav_bytes(recipe.seed,recipe.duration)
    monkeypatch.setattr(local_http.LocalHTTPSoundProvider,'generate',generate)
    novel=client.post('/api/novels',json={'title':'Sound recovery'}).json()
    url=f"/api/novels/{novel['id']}/sounds/generate-local"
    payload={'name':'Rain','prompt':'Rain on stone','duration':.5,'seed':3}
    assert client.post(url,json=payload).status_code==201
    next((tmp_path/'novels'/str(novel['id'])/'sounds').glob('*.wav')).unlink()
    response=client.post(url,json=payload)
    assert response.status_code==409 and 'different seed' in response.text
    assert calls==[3]
