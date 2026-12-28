import pytest
import json
from backend.services.autopilot.production import split_source, claim, step, recover
from backend.database.db import Session
from backend.models import AutopilotRun, Chapter
from sqlalchemy import select


def test_split_preserves_source():
    source='Introduction\n\n'+'A long paragraph. ' * 1500+'\nChapter 2\nThe end.\n'
    parts=split_source(source)
    assert ''.join(parts)==source
    assert all(len(part)<=20000 for part in parts)
    assert len(parts)>2


def test_simulated_run_is_persistent_and_never_generates_media(client):
    source='Chapter 1\nMira said, "We must go." Rowan replied, "I am ready."\nChapter 2\nThey walked into the forest.'
    response=client.post('/api/autopilot/runs',data={'title':'Simulation','text':source,'simulate':'true'})
    assert response.status_code==202, response.text
    run_id=response.json()['id']
    for _ in range(12):
        selected=claim()
        if selected is None: break
        assert selected==run_id
        step(selected)
    result=client.get(f'/api/autopilot/runs/{run_id}').json()
    assert result['status']=='simulated', result
    assert not result['state'].get('job_ids')
    assert result['state']['characters']
    with Session() as db:
        chapters=list(db.scalars(select(Chapter).where(Chapter.novel_id==result['novel_id']).order_by(Chapter.number)))
        assert ''.join(chapter.text for chapter in chapters)==source
        assert all(chapter.plan for chapter in chapters)


def test_cancel_and_recover(client):
    run=client.post('/api/autopilot/runs',data={'title':'Cancel','text':'A short story.'}).json()
    assert claim()==run['id']
    recover()
    assert client.get(f"/api/autopilot/runs/{run['id']}").json()['status']=='queued'
    assert client.post(f"/api/autopilot/runs/{run['id']}/cancel").json()['status']=='cancelled'
    assert claim() is None


def test_whitespace_before_first_heading_is_preserved():
    text='  \nChapter 1\nBeginning.\nChapter 2\nEnd.'
    pieces=split_source(text)
    assert len(pieces)==2
    assert ''.join(pieces)==text


def test_paid_production_requires_matching_approval(client, monkeypatch):
    import backend.api.main as api
    from backend.providers.director import OfflineDirector
    monkeypatch.setattr(api, 'analyze_chapter', lambda chapter_id, **kwargs: analyze_offline(chapter_id))
    monkeypatch.setattr(api, 'estimate_for_chapter', lambda *args: (None,None,{'provider':'openai','paid_required':True,'estimated_paid_total_micros':500000,'estimate_token':'a'*64}))
    def analyze_offline(chapter_id):
        with Session() as db:
            chapter=db.get(Chapter,chapter_id)
            plan=OfflineDirector().analyze(chapter.id,chapter.text,'fantasy',[])
            api.persist_plan_revision(db,chapter,plan,chapter.plan_revision)
    run=client.post('/api/autopilot/runs',data={'title':'Paid approval','text':'A brief story.','simulate':'false','mode':'economy','max_cost':'1'}).json()
    for _ in range(12):
        selected=claim()
        if selected is None: break
        step(selected)
    result=client.get(f"/api/autopilot/runs/{run['id']}").json()
    assert result['status']=='awaiting_authorization'
    assert not result['state'].get('job_ids')
    assert client.post(f"/api/autopilot/runs/{run['id']}/approve",json={'estimate_token':'b'*64,'confirmed':True}).status_code==409
    assert client.post(f"/api/autopilot/runs/{run['id']}/approve",json={'estimate_token':result['state']['estimate_token'],'confirmed':False}).status_code==409
    assert client.post(f"/api/autopilot/runs/{run['id']}/approve",json={'estimate_token':result['state']['estimate_token'],'confirmed':True}).status_code==200
    from backend.models import Job
    def fake_prepare(db, chapter, data, preferences):
        assert data.paid_confirmed and str(data.max_cost)=='0.5'
        assert data.approved_estimate_token=='a'*64
        job=Job(chapter_id=chapter.id,status='queued',stage='queued',progress=0)
        db.add(job)
        return job
    monkeypatch.setattr(api,'prepare_job',fake_prepare)
    assert claim()==run['id']
    step(run['id'])
    result=client.get(f"/api/autopilot/runs/{run['id']}").json()
    assert result['status']=='waiting' and len(result['state']['job_ids'])==1
    assert client.post(f"/api/autopilot/runs/{run['id']}/approve",json={'estimate_token':result['state']['estimate_token'],'confirmed':True}).status_code==409
    # Finish the synthetic job so later tests start with an empty queue.
    with Session() as db:
        db.get(Job,result['state']['job_ids'][0]).status='completed'
        db.get(AutopilotRun,run['id']).status='cancelled'
        db.commit()


def test_library_sound_is_assigned_without_generating_audio(client):
    from backend.models import SoundAsset
    from backend.schemas import Plan
    run=client.post('/api/autopilot/runs',data={'title':'Sound reuse','text':'Rain swept across the valley.'}).json()
    for _ in range(2): step(claim())
    with Session() as db:
        row=db.get(AutopilotRun,run['id'])
        chapter=db.scalar(select(Chapter).where(Chapter.novel_id==row.novel_id))
        plan=Plan.model_validate_json(chapter.plan)
        plan.scenes[0].sound_effects=['rain']
        chapter.plan=plan.model_dump_json()
        db.add(SoundAsset(novel_id=row.novel_id,name='rain ambience',path='test-fixture.wav'))
        db.commit()
    for _ in range(8):
        selected=claim()
        if selected is None: break
        step(selected)
    with Session() as db:
        chapter=db.scalar(select(Chapter).where(Chapter.novel_id==run['novel_id']))
        plan=Plan.model_validate_json(chapter.plan)
        assert len(plan.scenes[0].sound_cues)==1
        assert plan.scenes[0].sound_cues[0].volume==0.25


def test_parent_yields_while_child_runs_and_wakes_after_completion(client):
    from backend.models import Job
    from backend.services.autopilot.production import wake_waiting
    run=client.post('/api/autopilot/runs',data={'title':'Queue test','text':'A brief story.'}).json()
    step(claim())
    with Session() as db:
        row=db.get(AutopilotRun,run['id'])
        chapter=db.scalar(select(Chapter).where(Chapter.novel_id==row.novel_id))
        job=Job(chapter_id=chapter.id,status='running',stage='working',progress=25)
        db.add(job);db.flush()
        row.stage='producing';row.status='waiting';row.state_json=json.dumps({'job_ids':[job.id],'warnings':[]})
        job_id=job.id;db.commit()
    wake_waiting()
    assert client.get(f"/api/autopilot/runs/{run['id']}").json()['status']=='waiting'
    assert claim() is None
    with Session() as db:
        db.get(Job,job_id).status='completed';db.commit()
    wake_waiting()
    assert claim()==run['id']
    step(run['id'])
    resumed=client.get(f"/api/autopilot/runs/{run['id']}").json()
    assert resumed['status']=='queued' and resumed['stage']=='packaging'
    client.post(f"/api/autopilot/runs/{run['id']}/cancel")


def test_runpod_clip_plan_and_budget_are_bound_to_approval(client, monkeypatch):
    import backend.api.main as api
    from backend.providers.director import OfflineDirector
    from backend.services.costing.video import HailuoVideoSettings
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    monkeypatch.setattr(api,'configured_local_video',lambda *args: HailuoVideoSettings(price_6s_micros=100000,price_10s_micros=200000))
    monkeypatch.setattr(api,'estimate_for_chapter',lambda *args:(None,None,{'provider':'comfyui','paid_required':False,'estimated_paid_total_micros':0,'estimate_token':'a'*64}))
    def analyze_offline(chapter_id,**kwargs):
        with Session() as db:
            chapter=db.get(Chapter,chapter_id)
            plan=OfflineDirector().analyze(chapter.id,chapter.text,'fantasy',[])
            api.persist_plan_revision(db,chapter,plan,chapter.plan_revision)
    monkeypatch.setattr(api,'analyze_chapter',analyze_offline)
    run=client.post('/api/autopilot/runs',data={'title':'Clips','text':'Mira ran toward the distant gate.','simulate':'false','mode':'full','max_cost':'1','max_animated_seconds':'20'}).json()
    for _ in range(12):
        selected=claim()
        if selected is None: break
        step(selected)
    result=client.get(f"/api/autopilot/runs/{run['id']}").json()
    assert result['status']=='awaiting_authorization',result
    estimate=result['state']['estimates'][0]
    assert 0 < estimate['estimated_paid_total_micros'] <= 1000000
    assert all(clip in (6,10) for allocation in estimate['animation_planning']['allocations'] for clip in allocation['clips'])
    assert estimate['animation_planning']['estimated_seconds']<=20
    assert result['state']['estimated_total_micros']==estimate['estimated_paid_total_micros']
    client.post(f"/api/autopilot/runs/{run['id']}/cancel")


def test_combined_subtitles_use_prior_measured_duration():
    from backend.services.autopilot.assembly import combine_subtitles
    first='1\n00:00:00,200 --> 00:00:02,400\nFirst line.\n'
    second='1\n00:00:00,500 --> 00:00:01,500\nSecond line.\n'
    merged=combine_subtitles([(first,0),(second,3.25)])
    assert '2\n00:00:03,750 --> 00:00:04,750\nSecond line.' in merged


def test_paid_director_uses_bounded_separate_approval_and_durable_attempt(client, monkeypatch):
    import backend.api.main as api
    from backend.models import PaidDirectorAttempt
    from backend.providers.director import OfflineDirector
    monkeypatch.setattr(api,'provider_selections',lambda db:{'director':'runpod','voice':None,'image':'comfyui','video':None,'local_config':{}})
    monkeypatch.setattr(api,'paid_director_quote',lambda db,chapter,mode,*args:({'estimate_token':'c'*64,'estimated_micros':100000,'monthly_limit_micros':5000000},(__import__('types').SimpleNamespace(endpoint_id='example',model='test',max_tokens=500),)))
    monkeypatch.setattr(api,'estimate_for_chapter',lambda *args:(None,None,{'provider':'comfyui','paid_required':True,'estimated_paid_total_micros':400000,'estimate_token':'d'*64}))
    calls=[]
    def fake_analysis(chapter_id,data,token):
        calls.append(str(token))
        with Session() as db:
            chapter=db.get(Chapter,chapter_id)
            db.add(PaidDirectorAttempt(token=str(token),chapter_id=chapter_id,estimate_token=data.estimate_token,estimate_micros=100000,plan_revision=chapter.plan_revision,status='completed'))
            db.commit()
            api.persist_plan_revision(db,chapter,OfflineDirector().analyze(chapter.id,chapter.text,'fantasy',[]),chapter.plan_revision)
        return {'status':'completed'}
    monkeypatch.setattr(api,'start_paid_analysis',fake_analysis)
    run=client.post('/api/autopilot/runs',data={'title':'Paid planning','text':'Mira said, "Go."','simulate':'false','mode':'economy','max_cost':'0.5'}).json()
    for _ in range(4):
        selected=claim()
        if selected is None: break
        step(selected)
    result=client.get(f"/api/autopilot/runs/{run['id']}").json()
    assert result['stage']=='planning_authorization' and result['status']=='awaiting_authorization'
    assert calls==[]
    token=result['state']['estimate_token']
    assert client.post(f"/api/autopilot/runs/{run['id']}/approve",json={'estimate_token':token,'confirmed':True}).status_code==200
    for _ in range(10):
        selected=claim()
        if selected is None: break
        step(selected)
    result=client.get(f"/api/autopilot/runs/{run['id']}").json()
    assert len(calls)==1
    assert result['stage']=='authorization' and result['status']=='awaiting_authorization',result
    assert result['state']['planning_spent_micros']==100000
    assert result['state']['estimated_total_micros']==400000
    client.post(f"/api/autopilot/runs/{run['id']}/cancel")


def test_export_assembly_tracks_timing_and_animation_without_rendering(monkeypatch,tmp_path):
    from types import SimpleNamespace
    import backend.api.main as api
    import backend.jobs.worker as worker
    import backend.services.autopilot.assembly as assembly
    paths={}
    for job_id in (301,302):
        for name,content in [('episode.mp4','not real media'),('episode.srt','1\n00:00:00,000 --> 00:00:01,000\nLine\n'),('timeline.json',json.dumps({'scenes':[{'index':0,'animation':{'status':'runpod_hailuo','generated_seconds':4,'clip_count':1,'partial':True}}]}))]:
            path=tmp_path/f'{job_id}-{name}';path.write_text(content);paths[(job_id,name)]=path
    monkeypatch.setattr(api,'episode_output_path',lambda job_id,name:paths.get((job_id,name)))
    monkeypatch.setattr(worker,'duration',lambda path:5.0)
    monkeypatch.setattr(assembly,'ROOT',tmp_path)
    monkeypatch.setattr(assembly,'run_command',lambda args,run_id:__import__('pathlib').Path(args[-1]).write_text('synthetic; not a real media file'))
    chapters=[SimpleNamespace(id=1,title='One'),SimpleNamespace(id=2,title='Two')]
    jobs=[SimpleNamespace(id=301),SimpleNamespace(id=302)]
    manifest=assembly.assemble(1,chapters,jobs)
    assert manifest['duration_seconds']==10
    assert manifest['animation']['coverage_percent']==80
    assert manifest['animation']['clip_count']==2
    assert manifest['chapters'][1]['start_seconds']==5
    assert '00:00:05,000 --> 00:00:06,000' in (tmp_path/'autopilot/1/subtitles.srt').read_text()


def test_reference_jobs_yield_and_do_not_claim_manual_approval(client,monkeypatch):
    import backend.api.main as api
    from backend.models import Character, CharacterReferenceItem, ImageAsset, ReferenceGenerationJob
    from backend.schemas import Plan
    from backend.services.autopilot.production import wake_waiting
    run=client.post('/api/autopilot/runs',data={'title':'Reference','text':'Mira said, "Go."'}).json()
    for _ in range(3): step(claim())
    with Session() as db:
        row=db.get(AutopilotRun,run['id']);settings=json.loads(row.settings_json);settings['simulate']=False;row.settings_json=json.dumps(settings)
        row.stage='reference_queue';row.status='queued';db.commit()
    monkeypatch.setattr(api,'provider_selections',lambda db:{'director':'mock','voice':None,'image':'comfyui','video':None,'local_config':{}})
    def fake_reference(character_id,approval,token,*args):
        with Session() as db:
            character=db.get(Character,character_id)
            image=ImageAsset(novel_id=character.novel_id,name='Synthetic test image',path='synthetic.png');db.add(image);db.flush()
            item=CharacterReferenceItem(character_id=character_id,image_asset_id=image.id,approved=0);db.add(item);db.flush()
            job=ReferenceGenerationJob(character_id=character_id,status='completed',prompt='test',image_config='{}',reference_id=item.id)
            db.add(job);db.commit();return {'id':job.id}
    monkeypatch.setattr(api,'create_reference_job',fake_reference)
    step(claim())
    assert client.get(f"/api/autopilot/runs/{run['id']}").json()['status']=='waiting'
    wake_waiting();step(claim());step(claim())
    with Session() as db:
        item=db.scalar(select(CharacterReferenceItem).join(Character).where(Character.novel_id==run['novel_id']))
        assert item.approved==0 and item.autopilot_authorized==1
        chapter=db.scalar(select(Chapter).where(Chapter.novel_id==run['novel_id']))
        assert any(scene.reference_item_id==item.id for scene in Plan.model_validate_json(chapter.plan).scenes)
    client.post(f"/api/autopilot/runs/{run['id']}/cancel")


@pytest.mark.parametrize('change_voice',[False,True])
def test_paid_references_need_group_approval_and_count_toward_budget(client,monkeypatch,change_voice):
    import backend.api.main as api
    from backend.models import Character, CharacterReferenceItem, ImageAsset, PaidReferenceAttempt, ReferenceGenerationJob
    from backend.services.autopilot.production import wake_waiting
    run=client.post('/api/autopilot/runs',data={'title':'Paid reference','text':'Chapter 1\nMira said, "Go."\nChapter 2\nMira said, "Return."','max_cost':'1'}).json()
    for _ in range(3): step(claim())
    with Session() as db:
        row=db.get(AutopilotRun,run['id']);settings=json.loads(row.settings_json);settings['simulate']=False;row.settings_json=json.dumps(settings);row.stage='reference_estimate';row.status='queued';db.commit()
    monkeypatch.setattr(api,'provider_selections',lambda db:{'director':'mock','voice':None,'image':'runpod','video':None,'local_config':{}})
    monkeypatch.setattr(api,'reference_inputs',lambda db,cid,*args:(db.get(Character,cid),object(),'prompt'))
    monkeypatch.setattr(api,'estimate_for_chapter',lambda *args:(None,None,{'provider':'runpod','paid_required':True,'estimate_token':'f'*64,'estimated_paid_total_micros':300000}))
    monkeypatch.setattr(api,'reference_quote',lambda db,cid,settings,prompt:{'estimate_token':'e'*64,'estimate_micros':200000,'monthly_limit_micros':5000000,'monthly_reserved_micros':0})
    calls=[]
    def fake_reference(character_id,approval,token,*args):
        assert approval.paid_confirmed and str(approval.max_cost)=='0.2'
        calls.append(character_id)
        with Session() as db:
            character=db.get(Character,character_id);image=ImageAsset(novel_id=character.novel_id,name='Synthetic',path='synthetic.png');db.add(image);db.flush()
            item=CharacterReferenceItem(character_id=character_id,image_asset_id=image.id,approved=0);db.add(item);db.flush()
            job=ReferenceGenerationJob(character_id=character_id,status='completed',prompt='test',image_config='{}',reference_id=item.id);db.add(job);db.flush()
            db.add(PaidReferenceAttempt(job_id=job.id,estimate_micros=200000,monthly_limit_micros=5000000));db.commit();return {'id':job.id}
    monkeypatch.setattr(api,'create_reference_job',fake_reference)
    step(claim())
    result=client.get(f"/api/autopilot/runs/{run['id']}").json()
    assert result['stage']=='reference_authorization' and not calls
    assert result['state']['group_preflight']=={'base_episode_micros':600000}
    assert client.post(f"/api/autopilot/runs/{run['id']}/approve",json={'estimate_token':result['state']['estimate_token'],'confirmed':True}).status_code==200
    step(claim());assert calls
    wake_waiting();step(claim())
    result=client.get(f"/api/autopilot/runs/{run['id']}").json()
    assert result['state']['reference_spent_micros']==200000
    if change_voice:
        with Session() as db:
            character=db.scalar(select(Character).where(Character.novel_id==run['novel_id']))
            character.voice_id='changed-voice';db.commit()
    for _ in range(6):
        with Session() as db:
            row=db.get(AutopilotRun,run['id'])
            if row.stage=='queueing' or row.status in ('failed','awaiting_authorization'): break
        step(claim())
    result=client.get(f"/api/autopilot/runs/{run['id']}").json()
    if change_voice:
        assert result['stage']=='authorization' and result['status']=='awaiting_authorization',result
        assert any('inputs changed' in warning for warning in result['state']['warnings'])
    else:
        assert result['stage']=='queueing' and result['status']=='queued',result
        assert result['state']['estimated_total_micros']+result['state']['reference_spent_micros']<=result['settings']['max_cost_micros']
        assert result['state']['approved_estimate_token']==result['state']['estimate_token']
    client.post(f"/api/autopilot/runs/{run['id']}/cancel")


def test_director_memory_uses_only_valid_earlier_unreviewed_proposals(client):
    from backend.agents.continuity.extraction import ProposedFact
    from backend.agents.continuity.memory import context_for_chapter
    from backend.models import Novel, ContinuityProposal
    with Session() as db:
        novel=Novel(title='Continuity test');db.add(novel);db.flush()
        one=Chapter(novel_id=novel.id,number=1,title='One',text='Mira wears a blue cloak.')
        two=Chapter(novel_id=novel.id,number=2,title='Two',text='Mira walks onward.')
        three=Chapter(novel_id=novel.id,number=3,title='Three',text='Mira finds a crown.')
        db.add_all([one,two,three]);db.flush()
        for chapter,content in ((one,'Mira wears a blue cloak.'),(three,'Mira finds a crown.')):
            fact=ProposedFact(category='appearance',subject='Mira',content=content,start_chapter=chapter.number,excerpt=chapter.text,source_start=0,source_end=len(chapter.text))
            db.add(ContinuityProposal(chapter_id=chapter.id,fingerprint=str(chapter.id),data_json=fact.model_dump_json(),status='pending'))
        db.commit()
        context=context_for_chapter(db,two,include_autopilot_proposals=True)
        assert len(context)==1 and 'blue cloak' in context[0]['content']
        assert 'Unreviewed' in context[0]['content'] and 'crown' not in str(context)
        assert not context_for_chapter(db,one,include_autopilot_proposals=True)
        assert not context_for_chapter(db,two)
        from backend.agents.continuity.memory import reference_appearance_context
        from backend.models import Character
        from backend.providers.director import OfflineDirector
        plan=OfflineDirector().analyze(one.id,one.text,'fantasy',[]);plan.scenes[0].characters=['Mira'];one.plan=plan.model_dump_json()
        character=Character(novel_id=novel.id,name='Mira',voice_id='en-us');db.add(character);db.commit()
        appearance=reference_appearance_context(db,character)
        assert 'blue cloak' in appearance and 'crown' not in appearance


def test_reestimate_does_not_repeat_or_discard_paid_work(client):
    run=client.post('/api/autopilot/runs',data={'title':'Reestimate','text':'A short tale.'}).json()
    with Session() as db:
        row=db.get(AutopilotRun,run['id']);row.status='blocked';row.stage='budget';row.state_json=json.dumps({'planning_spent_micros':100000,'reference_spent_micros':100000,'approved_estimate_token':'a'*64});db.commit()
    path=f"/api/autopilot/runs/{run['id']}/reestimate"
    assert client.post(path,json={'max_cost':'0.1'}).status_code==400
    assert client.post(path,json={'max_cost':'1','max_animated_seconds':30}).status_code==200
    result=client.get(f"/api/autopilot/runs/{run['id']}").json()
    assert result['stage']=='importing' and result['settings']['max_cost_micros']==1000000
    assert 'approved_estimate_token' not in result['state']
    client.post(f"/api/autopilot/runs/{run['id']}/cancel")


def test_sound_anchor_uses_measured_segment_start():
    from backend.jobs.worker import sound_cue_offset
    from backend.schemas import Segment, SoundCue
    first=Segment(kind='narration',speaker='Narrator',text='Before the storm.')
    second=Segment(kind='narration',speaker='Narrator',text='Then the rain arrived.')
    cue=SoundCue(asset_id=1,anchor_segment_id=second.id,offset=.2)
    assert sound_cue_offset(cue,[first,second],[(0,2,'before'),(2.8,5,'rain')])==3.0


def test_episode_retry_reuses_job_and_blocks_unknown_paid_submissions(client):
    from backend.models import Job, ProviderAttempt
    run=client.post('/api/autopilot/runs',data={'title':'Retry','text':'A short story.'}).json()
    step(claim())
    with Session() as db:
        row=db.get(AutopilotRun,run['id']);chapter=db.scalar(select(Chapter).where(Chapter.novel_id==row.novel_id))
        job=Job(chapter_id=chapter.id,status='failed',stage='failed',progress=40,max_cost_micros=500000,reserved_micros=100000)
        db.add(job);db.flush()
        attempt=ProviderAttempt(job_id=job.id,provider='runpod',category='video',item_key='scene',request_hash='a'*64,estimate_micros=100000,reserved_micros=100000,status='uncertain')
        db.add(attempt);row.stage='producing';row.status='failed';row.state_json=json.dumps({'job_ids':[job.id]});db.commit();job_id=job.id;attempt_id=attempt.id
    path=f"/api/autopilot/runs/{run['id']}/retry"
    assert client.post(path).status_code==409
    with Session() as db:
        assert db.get(Job,job_id).status=='failed'
        db.get(ProviderAttempt,attempt_id).remote_id='remote-job';db.commit()
    result=client.post(path)
    assert result.status_code==200 and result.json()['status']=='waiting'
    with Session() as db:
        job=db.get(Job,job_id)
        assert job.status=='queued' and job.max_cost_micros==500000 and job.reserved_micros==100000
        job.status='cancelled';db.get(AutopilotRun,run['id']).status='cancelled';db.commit()


def test_unavailable_animation_falls_back_without_claiming_full_coverage(client,monkeypatch):
    import backend.api.main as api
    from backend.providers.director import OfflineDirector
    monkeypatch.setattr(api,'configured_local_video',lambda *args:None)
    monkeypatch.setattr(api,'estimate_for_chapter',lambda *args:(None,None,{'provider':'comfyui','paid_required':False,'estimated_paid_total_micros':0,'estimate_token':'a'*64}))
    def analyze_offline(chapter_id,**kwargs):
        with Session() as db:
            chapter=db.get(Chapter,chapter_id)
            api.persist_plan_revision(db,chapter,OfflineDirector().analyze(chapter.id,chapter.text,'fantasy',[]),chapter.plan_revision)
    monkeypatch.setattr(api,'analyze_chapter',analyze_offline)
    run=client.post('/api/autopilot/runs',data={'title':'Fallback','text':'A quiet forest.','simulate':'false','mode':'full'}).json()
    for _ in range(10):
        with Session() as db:
            current=db.get(AutopilotRun,run['id'])
            if current.stage=='queueing':break
        step(claim())
    result=client.get(f"/api/autopilot/runs/{run['id']}").json()
    assert result['stage']=='queueing'
    assert any('moving illustrations' in warning for warning in result['state']['warnings'])
    assert not result['state']['estimates'][0].get('animation_request')
    client.post(f"/api/autopilot/runs/{run['id']}/cancel")


def test_grouped_preflight_revalidates_existing_episode_quote_offline(client,monkeypatch):
    from types import SimpleNamespace
    import backend.api.main as api
    from backend.providers.image import ImageSettings
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    monkeypatch.setattr(api,'configured_image_settings',lambda *args:ImageSettings(provider='runpod',runpod_endpoint_id='example',checkpoint='fixture',price_micros=100000))
    run=client.post('/api/autopilot/runs',data={'title':'Quote snapshot','text':'Mira said, "Go."'}).json()
    step(claim());step(claim())
    with Session() as db:
        chapter=db.scalar(select(Chapter).where(Chapter.novel_id==run['novel_id']))
        preferences={'voice':'system','image':'runpod','local_config':{}}
        original=api.estimate_for_chapter(db,chapter,preferences)[2]
        shadow=SimpleNamespace(id=chapter.id,novel_id=chapter.novel_id,plan=chapter.plan,plan_revision=chapter.plan_revision)
        assert api.estimate_for_chapter(db,shadow,preferences)[2]['estimate_token']==original['estimate_token']
    client.post(f"/api/autopilot/runs/{run['id']}/cancel")


def test_simulated_animation_cap_is_shared_across_chapters(client):
    response=client.post('/api/autopilot/runs',data={'title':'Bounded','text':'Chapter 1\nA long first scene unfolds.\nChapter 2\nA second scene begins.','mode':'full','max_animated_seconds':'1.25'})
    run_id=response.json()['id']
    for _ in range(15):
        selected=claim()
        if selected is None:break
        step(selected)
    result=client.get(f'/api/autopilot/runs/{run_id}').json()
    assert result['status']=='simulated'
    allocations=[item['animation_planning']['estimated_seconds'] for item in result['state']['estimates']]
    assert sum(allocations)<=1.25
    assert result['state']['simulation']['planned_animation_seconds']<=1.25


def test_epub_sections_keep_titles_order_and_text(client,monkeypatch):
    import backend.api.autopilot as api
    sections=[{'title':'The Garden','text':'First passage.\nChapter within the passage\nMore text.'},{'title':'The Tower','text':'Second passage.'}]
    monkeypatch.setattr(api,'parse_epub_preview',lambda content:sections)
    response=client.post('/api/autopilot/runs',data={'title':'Imported'},files={'file':('story.epub',b'synthetic','application/epub+zip')})
    assert response.status_code==202,response.text
    run_id=response.json()['id'];step(claim())
    with Session() as db:
        chapters=list(db.scalars(select(Chapter).where(Chapter.novel_id==response.json()['novel_id']).order_by(Chapter.number)))
        assert [(c.title,c.text) for c in chapters]==[(s['title'],s['text']) for s in sections]
    client.post(f'/api/autopilot/runs/{run_id}/cancel')


def test_existing_project_is_reused_without_overwriting_its_plan(client):
    novel=client.post('/api/novels',json={'title':'Existing'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'Original','number':1,'text':'Mira said, "Hello."'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    response=client.post('/api/autopilot/runs',data={'novel_id':str(novel['id']),'simulate':'true'})
    assert response.status_code==202,response.text
    run_id=response.json()['id']
    for _ in range(12):
        selected=claim()
        if selected is None:break
        step(selected)
    result=client.get(f'/api/autopilot/runs/{run_id}').json()
    assert result['status']=='simulated' and result['novel_id']==novel['id']
    with Session() as db:
        chapters=list(db.scalars(select(Chapter).where(Chapter.novel_id==novel['id'])))
        assert len(chapters)==1
        updated=json.loads(chapters[0].plan)
        assert updated['scenes'][0]['segments']==plan['scenes'][0]['segments']
        assert updated['scenes'][0]['visual_prompt']==plan['scenes'][0]['visual_prompt']


def test_completed_episode_reuse_requires_matching_saved_plan_and_output(client,monkeypatch,tmp_path):
    import backend.services.autopilot.production as production
    from backend.models import Job
    monkeypatch.setattr(production,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Reuse'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The door opens.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    (tmp_path/'episode.mp4').write_bytes(b'synthetic fixture, not a video')
    with Session() as db:
        ch=db.get(Chapter,chapter['id'])
        job=Job(chapter_id=ch.id,status='completed',plan_snapshot=ch.plan,output='episode.mp4',resolution='1080p',aspect_ratio='16:9',normalize_audio=1,embed_subtitles=1)
        db.add(job);db.commit()
        settings={'existing_project':True,'simulate':False,'resolution':'1080p','mode':'economy'}
        assert production.reusable_episode(db,ch,settings).id==job.id
        settings['resolution']='720p'
        assert production.reusable_episode(db,ch,settings) is None
        settings.update(resolution='1080p',mode='full',max_animated_seconds=3)
        job.animation_snapshot=json.dumps({'mode':'full'})
        (tmp_path/'timeline.json').write_text(json.dumps({'scenes':[{'animation':{'generated_seconds':4}}]}))
        db.commit()
        assert production.reusable_jobs_by_chapter(db,novel['id'],settings)=={}
        settings['max_animated_seconds']=4
        assert production.reusable_jobs_by_chapter(db,novel['id'],settings)[ch.id].id==job.id


def test_autopilot_local_sound_generation_is_attached_and_anchored(client,monkeypatch):
    import backend.api.main as api
    import backend.providers.sound.local_http as sound
    from backend.schemas import Plan
    run=client.post('/api/autopilot/runs',data={'title':'Door','text':'The door opened.'}).json()
    step(claim());step(claim())
    with Session() as db:
        row=db.get(AutopilotRun,run['id']);settings=json.loads(row.settings_json);settings['simulate']=False
        row.settings_json=json.dumps(settings);row.stage='preparing';row.status='queued';db.commit()
    monkeypatch.setattr(api,'provider_selections',lambda db:{'director':'mock','voice':None,'image':'mock','video':None,'local_config':{'sound_local_url':'http://127.0.0.1:9999','sound_local_model_revision':'fixture'}})
    calls=[]
    monkeypatch.setattr(sound,'generate_cached',lambda novel,recipe,scope,check:(calls.append(recipe.prompt) or 'synthetic.wav'))
    step(claim())
    with Session() as db:
        chapter=db.scalar(select(Chapter).where(Chapter.novel_id==run['novel_id']))
        scene=Plan.model_validate_json(chapter.plan).scenes[0]
        assert calls==['door'] and len(scene.sound_cues)==1
        assert scene.sound_cues[0].anchor_segment_id==scene.segments[0].id
    client.post(f"/api/autopilot/runs/{run['id']}/cancel")


def test_reestimate_preserves_unfinished_analysis_and_preparation(client):
    for has_plan, expected in ((False,'analyzing'),(True,'preparing')):
        response=client.post('/api/autopilot/runs',data={'title':'Recovery','text':'Mira waits.'})
        run_id=response.json()['id'];step(claim())
        if has_plan:step(claim())
        with Session() as db:
            row=db.get(AutopilotRun,run_id);row.stage='budget';row.status='blocked';db.commit()
        result=client.post(f'/api/autopilot/runs/{run_id}/reestimate',json={'max_cost':'1'}).json()
        assert result['stage']==expected
        client.post(f'/api/autopilot/runs/{run_id}/cancel')
