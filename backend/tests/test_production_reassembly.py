"""Revision-selection checks use synthetic files and never start the worker."""
import hashlib
import json
from backend.database.db import ROOT, Session
from backend.models import AutopilotRun, Job


def test_reassembly_requires_explicit_compatible_completed_revisions(client, monkeypatch):
    novel=client.post('/api/novels',json={'title':'Assembly fixture'}).json()
    chapters=[client.post(f"/api/novels/{novel['id']}/chapters",json={'number':n,'title':f'Chapter {n}','text':f'Original scene {n}.'}).json() for n in (1,2)]
    source=''.join(c['text'] for c in chapters)
    with Session() as db:
        run=AutopilotRun(novel_id=novel['id'],source_text=source,source_hash=hashlib.sha256(source.encode()).hexdigest(),
            settings_json=json.dumps({'mode':'cinematic','output':'single','resolution':'720p','simulate':False}),
            state_json=json.dumps({'chapter_ids':[c['id'] for c in chapters],'youtube_metadata':{'suggested_title':'Fixture','suggested_description':'','tags':[]}}),
            status='completed',stage='completed')
        jobs=[Job(chapter_id=c['id'],status='completed',resolution='720p',aspect_ratio='16:9',video_encoder='libx264') for c in chapters]
        db.add_all([run,*jobs]);db.commit();run_id=run.id;ids=[j.id for j in jobs]
    for job_id in ids:
        folder=ROOT/'episodes'/str(job_id);folder.mkdir(parents=True,exist_ok=True)
        (folder/'episode.mp4').write_bytes(b'synthetic, not playable')
        (folder/'episode.srt').write_text('',encoding='utf-8')
    path=f'/api/autopilot/runs/{run_id}/reassemble'
    assert client.post(path,json={'job_ids':list(reversed(ids))}).status_code==400
    assert client.post(path,json={'job_ids':[ids[0],ids[0]]}).status_code==400
    with Session() as db:
        job=db.get(Job,ids[1]);job.resolution='1080p';db.commit()
    assert client.post(path,json={'job_ids':ids}).status_code==400
    with Session() as db:
        job=db.get(Job,ids[1]);job.resolution='720p';db.commit()
    result=client.post(path,json={'job_ids':ids})
    assert result.status_code==202,result.text
    assert result.json()['stage']=='packaging' and result.json()['state']['job_ids']==ids
    assert result.json()['state']['reassembled_from_run_id']==run_id
    # Exercise the orchestration with an in-memory assembly substitute, never FFmpeg.
    from backend.services.autopilot import assembly, production
    new_id=result.json()['id'];seen=[]
    def fake_assemble(run, selected_chapters, selected_jobs, **kwargs):
        seen.extend(job.id for job in selected_jobs)
        (ROOT/'autopilot'/str(run)).mkdir(parents=True,exist_ok=True)
        return {'chapters':[{'title':chapter.title,'start_seconds':index} for index,chapter in enumerate(selected_chapters)],
            'duration_seconds':2,'animation':{'coverage_percent':0,'fallback_scenes':[]}}
    monkeypatch.setattr(assembly,'assemble',fake_assemble)
    with Session() as db:
        queued=db.get(AutopilotRun,new_id);queued.status='running';db.commit()
    production._step(new_id)
    assert seen==ids
    with Session() as db:
        completed=db.get(AutopilotRun,new_id)
        assert completed.stage=='completed' and completed.status=='completed_with_warnings'
