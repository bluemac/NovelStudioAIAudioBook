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


def test_non_simulated_paid_estimate_is_blocked(client, monkeypatch):
    import backend.api.main as api
    from backend.providers.director import OfflineDirector
    monkeypatch.setattr(api, 'analyze_chapter', lambda chapter_id, **kwargs: analyze_offline(chapter_id))
    monkeypatch.setattr(api, 'estimate_for_chapter', lambda *args: (None,None,{'paid_required':True,'estimated_paid_total_micros':500000}))
    def analyze_offline(chapter_id):
        with Session() as db:
            chapter=db.get(Chapter,chapter_id)
            plan=OfflineDirector().analyze(chapter.id,chapter.text,'fantasy',[])
            api.persist_plan_revision(db,chapter,plan,chapter.plan_revision)
    run=client.post('/api/autopilot/runs',data={'title':'Paid block','text':'A brief story.','simulate':'false'}).json()
    for _ in range(12):
        selected=claim()
        if selected is None: break
        step(selected)
    result=client.get(f"/api/autopilot/runs/{run['id']}").json()
    assert result['status']=='blocked'
    assert not result['state'].get('job_ids')
    assert 'paid authorization' in result['error']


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
    assert client.get(f"/api/autopilot/runs/{run['id']}").json()['status']=='completed_with_warnings'
