"""Two-chapter API/worker workflow; all media operations are simulated."""
import io
import json
from pathlib import Path
from PIL import Image
from backend.database.db import ROOT, Session
from backend.models import Job


def test_two_chapter_snapshots_recovery_and_exports(client,monkeypatch,tmp_path):
    from backend.jobs import worker
    from backend.api import main as api
    from backend.services import sound_synthesis
    novel=client.post('/api/novels',json={'title':'Offline two-chapter workflow'}).json(); base=f"/api/novels/{novel['id']}"
    chapters=[client.post(base+'/chapters',json={'number':n,'title':f'Chapter {n}','text':text}).json() for n,text in [(1,'“Wait,” Mira said.'),(2,'Mira raised the lantern.')]]
    assert client.post(f"/api/chapters/{chapters[0]['id']}/analyze").status_code==200
    char=client.get(base+'/characters').json()[0]
    image_data=io.BytesIO();Image.new('RGB',(64,64),'purple').save(image_data,format='PNG')
    image=client.post(base+'/images',data={'name':'Lantern'},files={'file':('lantern.png',image_data.getvalue(),'image/png')}).json()
    ref=client.post(f"/api/characters/{char['id']}/references",json={'image_asset_id':image['id'],'approved':True,'start_chapter':2}).json()
    assert ref['id'] not in [item['id'] for item in client.get(f"/api/chapters/{chapters[0]['id']}/available-references").json()]
    assert ref['id'] in [item['id'] for item in client.get(f"/api/chapters/{chapters[1]['id']}/available-references").json()]
    proposal=client.post(f"/api/chapters/{chapters[1]['id']}/continuity-proposals").json()[0]
    fact={'category':'object','subject':'Mira','content':'A blue lantern','start_chapter':2,'end_chapter':None}
    assert client.post(f"/api/continuity-proposals/{proposal['id']}/accept",json=fact).status_code==200
    assert client.get(f"/api/chapters/{chapters[0]['id']}/story-context").json()==[]
    assert any(x['content']=='A blue lantern' for x in client.get(f"/api/chapters/{chapters[1]['id']}/story-context").json())
    assert client.post(f"/api/chapters/{chapters[1]['id']}/analyze").status_code==200
    sound=client.post(base+'/sounds/synthesize',json={'name':'Wind','kind':'wind','duration':.5,'seed':8}).json()
    for relative in (image['path'],sound['path']):
        target=tmp_path/relative;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/relative).read_bytes())
    monkeypatch.setattr(worker,'ROOT',tmp_path);monkeypatch.setattr(api,'ROOT',tmp_path);monkeypatch.setattr(sound_synthesis,'ROOT',tmp_path)
    monkeypatch.setattr(worker,'duration',lambda path:4.0 if Path(path).name.startswith('scene-') else 1.0)
    speech_calls=[]
    def speech(text,voice,path,*args):speech_calls.append(text);Path(path).write_bytes(b'simulated speech')
    monkeypatch.setattr(worker.media,'speech',speech)
    image_calls=[]; sound_variants=[]
    class FakeImage:
        def generate(self,prompt,output,check,*,reference=None):
            check(); image_calls.append(reference.read_bytes() if reference else None); output.write_bytes(b'simulated image')
    monkeypatch.setattr(worker,'image_provider',lambda settings:FakeImage())
    original_synthesize=worker.synthesize_sound
    def capture_sound(*args):
        relative,config=original_synthesize(*args);sound_variants.append((relative,(tmp_path/relative).stat().st_mtime_ns));return relative,config
    monkeypatch.setattr(worker,'synthesize_sound',capture_sound)
    fail={'enabled':False,'done':False}; commands=[]
    def render(args):
        commands.append(args)
        if fail['enabled'] and not fail['done'] and '-c:v' in args:fail['done']=True;raise RuntimeError('simulated interruption')
        Path(args[-1]).write_bytes(b'simulated media')
    monkeypatch.setattr(worker,'run',render)
    jobs=[]
    for index,chapter in enumerate(chapters):
        plan_url=f"/api/chapters/{chapter['id']}/plan-revisions"; state=client.get(plan_url).json();plan=state['plan']
        plan['scenes'][0]['image_asset_id']=image['id']
        if index:
            monkeypatch.setenv('IMAGE_PROVIDER','comfyui');monkeypatch.setenv('COMFYUI_CHECKPOINT','fake.safetensors')
            plan['scenes'][0]['image_asset_id']=None;plan['scenes'][0]['reference_item_id']=ref['id']
            plan['scenes'][0]['sound_cues']=[{'asset_id':sound['id'],'offset':0,'volume':.4}]
        saved=client.put(plan_url,json={'expected_revision':state['current_revision'],'plan':plan});assert saved.status_code==200,saved.text
        revision=saved.json()['current_revision'];plan=saved.json()['plan']
        timeline_url=f"/api/chapters/{chapter['id']}/timeline-v3"
        timeline=client.get(timeline_url).json();timeline['visual'][0]['camera']='pan left'
        timeline_saved=client.put(timeline_url,json=timeline);assert timeline_saved.status_code==200,timeline_saved.text
        revision=timeline_saved.json()['timeline']['revision'];plan=timeline_saved.json()['plan']
        assert client.put(timeline_url,json=timeline).status_code==409
        options={'resolution':'preview','max_images':0,'expected_plan_revision':revision}
        if index:
            options['max_images']=1
            options.update(regenerate_speech_ids=[plan['scenes'][0]['segments'][0]['id']],regenerate_sound_ids=[plan['scenes'][0]['sound_cues'][0]['id']]);fail['enabled']=True
        job=client.post(f"/api/chapters/{chapter['id']}/jobs",json=options).json();jobs.append(job)
        # Change the saved revision after queueing; the job keeps the previous snapshot.
        plan['scenes'][0]['visual_prompt']='Changed after queue'
        assert client.put(plan_url,json={'expected_revision':revision,'plan':plan}).status_code==200
        with Session() as db:
            record=db.get(Job,job['id']);assert record.plan_revision_snapshot==revision
            assert json.loads(record.plan_snapshot)['scenes'][0]['visual_prompt']!='Changed after queue'
            if index:
                for item in json.loads(record.reference_snapshot).values():
                    target=tmp_path/item['path'];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/item['path']).read_bytes())
        assert worker.claim()==job['id'];worker.execute(job['id'])
        if index:
            assert client.get(f"/api/jobs/{job['id']}").json()['status']=='failed'
            calls=len(speech_calls);assert client.post(f"/api/jobs/{job['id']}/retry").status_code==200
            assert worker.claim()==job['id'];worker.execute(job['id']);assert len(speech_calls)==calls
            assert len(image_calls)==1 and image_calls[0]==image_data.getvalue()
            assert len(sound_variants)==2 and sound_variants[0]==sound_variants[1]
        state=client.get(f"/api/jobs/{job['id']}").json();assert state['status']=='completed',state['error']
        for suffix in ('mp4','mp3','srt'):
            response=client.get(f"/api/jobs/{job['id']}/files/{suffix}");assert response.status_code==200
        manifest=json.loads((tmp_path/'episodes'/str(job['id'])/'timeline.json').read_text())
        assert manifest['duration']>0 and manifest['scenes'][0]['speech']
        provenance = manifest['scenes'][0]['image_provenance']
        if index:
            assert provenance['provider'] == 'comfyui' and provenance['reference_id'] == ref['id']
            assert isinstance(provenance['seed'], int) and provenance['workflow'] == 'comfyui-img2img-v1'
        else:
            assert provenance == {'source':'upload', 'asset_id':image['id']}
    assert (tmp_path/'episodes'/str(jobs[0]['id'])/'episode.mp4').read_bytes()==b'simulated media'
