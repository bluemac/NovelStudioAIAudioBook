import io
import json
import wave


def test_procedural_sounds_are_bounded_reproducible_and_separate(client):
    novel=client.post('/api/novels',json={'title':'Procedural sounds'}).json()
    base=f"/api/novels/{novel['id']}/sounds/synthesize"
    payload={'name':'Synthetic wind','kind':'wind','duration':.5,'seed':42}
    first=client.post(base,json=payload)
    assert first.status_code==201
    first=first.json(); assert first['source_type']=='procedural'
    assert json.loads(first['generation_json'])['algorithm']=='procedural-v2'
    audio=client.get(f"/api/sounds/{first['id']}/file").content
    with wave.open(io.BytesIO(audio),'rb') as wav:
        assert wav.getnchannels()==1 and wav.getframerate()==22050
        assert abs(wav.getnframes()/wav.getframerate()-.5)<.001
        assert any(wav.readframes(wav.getnframes()))
    repeated=client.post(base,json=payload).json()
    assert repeated['path']==first['path']
    variant=client.post(base,json={**payload,'name':'Wind variation','seed':43}).json()
    assert variant['path']!=first['path']
    assert client.get(f"/api/sounds/{first['id']}/file").content==audio
    for bad in ({**payload,'duration':11},{**payload,'seed':-1},{**payload,'kind':'unknown'},{**payload,'name':'  '}):
        assert client.post(base,json=bad).status_code==422
    assert client.post('/api/novels/999999/sounds/synthesize',json=payload).status_code==404


def test_selected_procedural_sound_regenerates_once_and_retries(client, monkeypatch):
    import shutil
    import pytest
    from uuid import uuid4
    from backend.database.db import Session
    from backend.models import Job
    from backend.jobs import worker
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe, and a local speech engine are required')
    novel=client.post('/api/novels',json={'title':'Cue variation'}).json()
    sound=client.post(f"/api/novels/{novel['id']}/sounds/synthesize",json={'name':'Rain','kind':'rain','duration':.5,'seed':12}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The rain came.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    plan['scenes'][0]['sound_cues']=[{'asset_id':sound['id'],'offset':0,'volume':.3}]
    plan=client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).json()
    cue_id=plan['scenes'][0]['sound_cues'][0]['id']
    url=f"/api/chapters/{chapter['id']}/jobs"
    assert client.post(url,json={'regenerate_sound_ids':[str(uuid4())]}).status_code==400
    assert client.post(url,json={'regenerate_sound_ids':[cue_id,cue_id]}).status_code==422
    job=client.post(url,json={'resolution':'preview','regenerate_sound_ids':[cue_id]}).json()
    with Session() as db:
        recipe=json.loads(db.get(Job,job['id']).regenerated_sounds)[cue_id]
        assert recipe['kind']=='rain' and recipe['seed']==12
    original_synthesize=worker.synthesize_sound;variants=[]
    def capture(*args):
        result=original_synthesize(*args)
        path=worker.ROOT/result[0]
        variants.append((result[0],path.stat().st_mtime_ns))
        return result
    monkeypatch.setattr(worker,'synthesize_sound',capture)
    real_run=worker.run; failed=[False]
    def fail_once(command):
        if '-c:v' in command and not failed[0]: failed[0]=True; raise RuntimeError('Simulated assembly failure')
        return real_run(command)
    monkeypatch.setattr(worker,'run',fail_once)
    def execute():
        with Session() as db:
            record=db.get(Job,job['id']);record.status='running';db.commit()
        worker.execute(job['id'])
        return client.get(f"/api/jobs/{job['id']}").json()
    assert execute()['status']=='failed'
    assert len(variants)==1 and variants[0][0]!=sound['path']
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code==200
    result=execute();assert result['status']=='completed',result['error']
    assert len(variants)==2 and variants[0]==variants[1]
    original=client.get(f"/api/sounds/{sound['id']}/file")
    assert original.status_code==200
    uploaded=client.post(f"/api/novels/{novel['id']}/sounds",data={'name':'Uploaded'},files={'file':('uploaded.wav',original.content,'audio/wav')}).json()
    plan['scenes'][0]['sound_cues'][0]['asset_id']=uploaded['id']
    assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan).status_code==200
    assert client.post(url,json={'regenerate_sound_ids':[cue_id]}).status_code==400


def test_every_procedural_effect_changes_with_its_seed(client):
    novel=client.post('/api/novels',json={'title':'Sound variation seeds'}).json()
    url=f"/api/novels/{novel['id']}/sounds/synthesize"
    for kind in ('wind','rain','magic'):
        first=client.post(url,json={'name':'One','kind':kind,'duration':.5,'seed':7}).json()
        second=client.post(url,json={'name':'Two','kind':kind,'duration':.5,'seed':8}).json()
        assert client.get(f"/api/sounds/{first['id']}/file").content != client.get(f"/api/sounds/{second['id']}/file").content
