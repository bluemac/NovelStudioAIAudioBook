"""Validate lighting choices and filter construction without running FFmpeg."""
from backend.services.animation import visual_cuts_graph


def test_lighting_filter_is_opt_in_and_can_combine_with_particles():
    plain=visual_cuts_graph(['static'],[0],640,360,3,'cut')
    assert 'eq=brightness' not in plain
    graph=visual_cuts_graph(['static','pan left'],[0,1],640,360,3,'fade',True,True)
    assert "eq=brightness='0.035*sin(t*0.6)':eval=frame" in graph
    assert 'overlay=' in graph and 'fade=t=in' in graph


def test_lighting_survives_revision_and_job_snapshot(client):
    from backend.database.db import Session
    from backend.models import Job
    from backend.schemas import Plan
    novel=client.post('/api/novels',json={'title':'Lighting snapshot'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'The lantern glowed.'}).json()
    base=f"/api/chapters/{chapter['id']}"
    plan=client.post(base+'/analyze').json()
    plan['scenes'][0]['visual_effects']=['animated_lighting','particles']
    assert client.put(base+'/plan',json=plan).status_code==200
    response=client.post(base+'/jobs',json={'max_images':1})
    assert response.status_code==202,response.text
    with Session() as db:
        saved=Plan.model_validate_json(db.get(Job,response.json()['id']).plan_snapshot)
        assert saved.scenes[0].visual_effects==['animated_lighting','particles']
    assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code==200


def test_worker_adds_lighting_to_simulated_particle_scene(client,monkeypatch,tmp_path):
    import hashlib
    from pathlib import Path
    from backend.api import main as api
    from backend.jobs import worker
    novel=client.post('/api/novels',json={'title':'Lighting graph'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'The lantern glowed.'}).json()
    base=f"/api/chapters/{chapter['id']}";plan=client.post(base+'/analyze').json()
    plan['scenes'][0]['visual_effects']=['particles','animated_lighting']
    plan['scenes'][0]['segments'][0]['start_offset']=1
    assert client.put(base+'/plan',json=plan).status_code==200
    response=client.post(base+'/jobs',json={'max_images':1,'resolution':'preview'})
    assert response.status_code==202,response.text
    job_id=response.json()['id']
    monkeypatch.setattr(worker,'ROOT',tmp_path);monkeypatch.setattr(api,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'duration',lambda path:2.0 if Path(path).name.startswith('scene-') else 1.0)
    monkeypatch.setattr(worker.media,'speech',lambda text,voice,path,*args:Path(path).write_bytes(b'speech'))
    stale=tmp_path/'cache'/'particles-v1.png';stale.parent.mkdir(parents=True);stale.write_bytes(b'stale particles')
    silence_key=hashlib.sha256(b'silence-v1:1.000000').hexdigest()
    (tmp_path/'cache'/(silence_key+'.wav')).write_bytes(b'not silence')
    particle_calls=[]
    def overlay(output): particle_calls.append(output);Path(output).write_bytes(b'particles')
    monkeypatch.setattr(worker.media,'particle_overlay',overlay)
    class Image:
        def generate(self,prompt,output,check,**kwargs):Path(output).write_bytes(b'image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:Image())
    commands=[]
    def simulated(args):commands.append(args);Path(args[-1]).write_bytes(b'media')
    monkeypatch.setattr(worker,'run',simulated)
    assert worker.claim()==job_id;worker.execute(job_id)
    state=client.get(f'/api/jobs/{job_id}').json()
    assert state['status']=='completed',state['error']
    assert any("eq=brightness='0.035*sin(t*0.6)':eval=frame" in arg for command in commands for arg in command)
    assert len(particle_calls)==1 and stale.read_bytes()==b'stale particles'
    assert any('anullsrc=r=44100:cl=stereo' in command for command in commands)
    assert any(str(tmp_path/'episodes'/str(job_id)/'particles-v1.png') in command for command in commands)
