"""Local API for creating and monitoring durable Autopilot runs."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
from typing import Literal
from decimal import Decimal
from pydantic import BaseModel, Field
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from ..database.db import ROOT
from sqlalchemy import select, text
from ..database.db import Session
from ..models import AutopilotRun, Novel, Chapter, Job, ProviderAttempt, RemoteImageRequest, ReferenceGenerationJob
from ..services.autopilot.production import public
from ..services.imports import parse_epub_preview, parse_pdf_preview
from ..services.costing.budget import dollars_to_micros
from ..jobs.state import matches_plan

router = APIRouter(prefix='/api/autopilot', tags=['Autopilot'])

@router.post('/runs', status_code=202)
async def create_run(title: str = Form(''), text: str = Form(''), novel_id: int | None = Form(None, gt=0), style: str = Form('cinematic anime fantasy'),
                     mode: Literal['economy','cinematic','full'] = Form('cinematic'),
                     output: Literal['single','series'] = Form('single'),
                     resolution: Literal['720p','1080p','4k'] = Form('1080p'),
                     simulate: bool = Form(True), max_cost: str = Form('0'), max_animated_seconds: float = Form(3600, ge=0, le=3600, allow_inf_nan=False), file: UploadFile | None = File(None)):
    title=title.strip(); style=style.strip()
    if (novel_id is None and not 1 <= len(title) <= 200) or not 1 <= len(style) <= 100:
        raise HTTPException(400,'Enter a project title and visual style within the length limits.')
    warnings=[]; sections=None
    if novel_id is not None and (text.strip() or (file and file.filename)):
        raise HTTPException(400,'Choose either an existing project or new story input.')
    if file and file.filename:
        if text.strip(): raise HTTPException(400,'Provide either pasted text or one file, not both.')
        suffix=Path(file.filename).suffix.lower()
        if suffix not in ('.txt','.epub','.pdf'): raise HTTPException(400,'Choose a TXT, EPUB, or PDF file.')
        content=await file.read(10_000_001)
        if len(content)>10_000_000: raise HTTPException(413,'File exceeds 10 MB.')
        if suffix=='.txt':
            try: text=content.decode('utf-8-sig')
            except UnicodeDecodeError as exc: raise HTTPException(400,'TXT must be UTF-8 encoded.') from exc
        elif suffix=='.epub':
            sections=parse_epub_preview(content)
            text=''.join(section['text'] for section in sections)
            warnings.append('EPUB text was extracted in reading order; formatting is not preserved.')
        else:
            extracted=parse_pdf_preview(content)
            text='\n\n'.join(section['text'] for section in extracted['sections'])
            if extracted['skipped_pages']: warnings.append('Unreadable or skipped PDF pages: '+', '.join(map(str,extracted['skipped_pages'])))
            warnings.append('PDF text was extracted page by page; review its reading order.')
    if novel_id is None and (not text.strip() or len(text)>4_000_000): raise HTTPException(400,'Provide 1 to 4,000,000 characters of story text.')
    try: max_cost_micros=dollars_to_micros(max_cost)
    except ValueError as exc: raise HTTPException(400,str(exc)) from exc
    settings={'style':style,'mode':mode,'output':output,'resolution':resolution,'simulate':simulate,'max_cost_micros':max_cost_micros,'max_animated_seconds':max_animated_seconds}
    with Session() as db:
        state={'warnings':warnings}
        if novel_id is not None:
            novel=db.get(Novel,novel_id)
            if not novel: raise HTTPException(404,'Novel project not found.')
            chapters=list(db.scalars(select(Chapter).where(Chapter.novel_id==novel_id).order_by(Chapter.number)))
            if not chapters: raise HTTPException(400,'The selected project has no chapters.')
            text=''.join(chapter.text for chapter in chapters)
            settings['existing_project']=True;settings['style']=novel.style
            state['preserved_plan_chapter_ids']=[chapter.id for chapter in chapters if chapter.plan]
        else:
            novel=Novel(title=title,style=style);db.add(novel);db.flush()
            if sections is not None: state['source_sections']=sections
        run=AutopilotRun(novel_id=novel.id,source_text=text,source_hash=hashlib.sha256(text.encode()).hexdigest(),settings_json=json.dumps(settings),state_json=json.dumps(state,ensure_ascii=False),stage='importing',status='queued',progress=0,cancel_requested=0)
        db.add(run);db.commit();return public(run,db)

class ReassembleRequest(BaseModel):
    job_ids: list[int] = Field(min_length=1, max_length=500)

@router.post('/runs/{run_id}/reassemble', status_code=202)
def reassemble_run(run_id:int, data:ReassembleRequest):
    """Queue packaging of explicitly selected completed episode revisions."""
    from ..api.main import episode_output_path
    with Session() as db:
        old=db.get(AutopilotRun,run_id)
        if not old: raise HTTPException(404,'Production run not found.')
        old_settings=json.loads(old.settings_json);old_state=json.loads(old.state_json or '{}')
        if old_settings.get('simulate') or old.status not in ('completed','completed_with_warnings'):
            raise HTTPException(400,'Choose a completed non-simulated production.')
        chapters=list(db.scalars(select(Chapter).where(Chapter.novel_id==old.novel_id).order_by(Chapter.number)))
        if not chapters or old_state.get('chapter_ids') != [chapter.id for chapter in chapters]:
            raise HTTPException(409,'The project chapter list changed; create a new production to review its contents.')
        if len(data.job_ids)!=len(chapters) or len(set(data.job_ids))!=len(data.job_ids):
            raise HTTPException(400,'Choose one distinct completed episode for every chapter.')
        jobs=[db.get(Job,job_id) for job_id in data.job_ids]
        if any(not job or job.chapter_id!=chapter.id or job.status!='completed' for job,chapter in zip(jobs,chapters)):
            raise HTTPException(400,'Every selected episode must be completed and belong to the corresponding chapter.')
        if any(not episode_output_path(job.id,'episode.mp4') or not episode_output_path(job.id,'episode.srt') for job in jobs):
            raise HTTPException(400,'A selected episode video or subtitle file is unavailable.')
        if len({(job.resolution,job.aspect_ratio,job.video_encoder) for job in jobs}) != 1:
            raise HTTPException(400,'Selected episodes must use the same resolution, aspect ratio, and video encoder for assembly.')
        settings={**old_settings,'output':'single','simulate':False,'resolution':jobs[0].resolution}
        metadata=old_state.get('youtube_metadata') or {'suggested_title':db.get(Novel,old.novel_id).title,'suggested_description':'','tags':[]}
        state={'chapter_ids':[chapter.id for chapter in chapters], 'job_ids':data.job_ids, 'youtube_metadata':metadata,
               'warnings':['Reassembled using explicitly selected episode revisions; metadata and source hash refer to the original production.'], 'reassembled_from_run_id':old.id}
        run=AutopilotRun(novel_id=old.novel_id,source_text=old.source_text,source_hash=old.source_hash,
            settings_json=json.dumps(settings),state_json=json.dumps(state,ensure_ascii=False),stage='packaging',status='queued',progress=90,cancel_requested=0)
        db.add(run);db.commit();return public(run,db)

@router.get('/runs')
def list_runs():
    with Session() as db:
        return [public(run,db) for run in db.scalars(select(AutopilotRun).order_by(AutopilotRun.id.desc()).limit(100))]

@router.get('/runs/{run_id}')
def get_run(run_id: int):
    with Session() as db:
        run=db.get(AutopilotRun,run_id)
        if not run: raise HTTPException(404,'Production run not found.')
        return public(run,db)

@router.post('/runs/{run_id}/cancel')
def cancel_run(run_id: int):
    with Session() as db:
        run=db.get(AutopilotRun,run_id)
        if not run: raise HTTPException(404,'Production run not found.')
        if run.status in ('queued','running','waiting','awaiting_authorization'):
            run.cancel_requested=1
            if run.status in ('queued','awaiting_authorization'): run.status='cancelled';run.stage='cancelled'
            db.commit()
        return public(run,db)

@router.post('/runs/{run_id}/retry')
def retry_run(run_id: int):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        run=db.get(AutopilotRun,run_id)
        if not run: raise HTTPException(404,'Production run not found.')
        if run.status!='failed': raise HTTPException(409,'Only failed runs can be retried.')
        if run.stage=='producing':
            state=json.loads(run.state_json or '{}');ids=state.get('job_ids',[])
            jobs=list(db.scalars(select(Job).where(Job.id.in_(ids))))
            if not ids or len(jobs)!=len(ids): raise HTTPException(409,'An episode job is missing; review the production before retrying.')
            retryable=[job for job in jobs if job.status in ('failed','cancelled')]
            if any(job.status not in ('failed','cancelled','completed','queued','running') for job in jobs):
                raise HTTPException(409,'An episode is not available for retry; review it in Episode Studio.')
            now=datetime.now(timezone.utc).replace(tzinfo=None)
            for job in retryable:
                if job.approval_expires_at and job.approval_expires_at<=now:
                    raise HTTPException(409,'An episode approval expired; create a newly approved production.')
                if db.scalar(select(Job.id).where(Job.chapter_id==job.chapter_id,Job.id!=job.id,Job.status.in_(['queued','running']))):
                    raise HTTPException(409,'Another episode job is active for this chapter.')
                unknown=db.scalar(select(ProviderAttempt.id).where(ProviderAttempt.job_id==job.id,ProviderAttempt.remote_id.is_(None)).limit(1))
                unknown_image=db.scalar(select(RemoteImageRequest.id).where(RemoteImageRequest.job_id==job.id,RemoteImageRequest.remote_id.is_(None)).limit(1))
                if unknown or unknown_image:
                    raise HTTPException(409,'A paid submission has no recoverable remote ID. Review the attempt and provider history before retrying.')
            for job in retryable:
                job.status='queued';job.stage='queued';job.progress=0;job.error=None;job.cancel_requested=0
                chapter=db.get(Chapter,job.chapter_id)
                if chapter and matches_plan(job,chapter): chapter.status='queued'
            run.status='waiting' if retryable or any(job.status in ('queued','running') for job in jobs) else 'queued'
        else:
            state=json.loads(run.state_json or '{}')
            reference_active=run.stage=='references_wait' and bool(db.scalar(select(ReferenceGenerationJob.id).where(ReferenceGenerationJob.id.in_(state.get('reference_job_ids',[])),ReferenceGenerationJob.status.in_(['queued','running','finalizing'])).limit(1)))
            run.status='waiting' if reference_active else 'queued'
        run.error=None;run.cancel_requested=0;db.commit();return public(run,db)


class ProductionApproval(BaseModel):
    estimate_token: str = Field(pattern=r'^[0-9a-f]{64}$')
    confirmed: bool

@router.post('/runs/{run_id}/approve')
def approve_run(run_id: int, approval: ProductionApproval):
    # Approve only the exact server-created production scope; no provider is called here.
    from sqlalchemy import text
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        run=db.get(AutopilotRun,run_id)
        if not run: raise HTTPException(404,'Production run not found.')
        if run.status!='awaiting_authorization' or run.stage not in ('authorization','planning_authorization','reference_authorization'):
            raise HTTPException(409,'This production is not waiting for approval.')
        state=json.loads(run.state_json or '{}')
        if not approval.confirmed or approval.estimate_token!=state.get('estimate_token'):
            raise HTTPException(409,'Review and confirm the current production estimate.')
        if run.stage=='planning_authorization':
            state['planning_approved_token']=approval.estimate_token
            run.stage='analyzing'
        elif run.stage=='reference_authorization':
            state['reference_approved_token']=approval.estimate_token
            run.stage='reference_queue'
        else:
            state['approved_estimate_token']=approval.estimate_token
            run.stage='queueing'
        run.state_json=json.dumps(state,ensure_ascii=False)
        run.status='queued';run.error=None
        db.commit();return public(run,db)


@router.get('/runs/{run_id}/files/{kind}')
def production_file(run_id: int, kind: str):
    names={'video':('video.mp4','video/mp4'),'subtitles':('subtitles.srt','application/x-subrip'),'thumbnail':('thumbnail.jpg','image/jpeg'),'manifest':('manifest.json','application/json'),'metadata':('metadata.json','application/json')}
    if kind not in names: raise HTTPException(404,'Unknown production output.')
    with Session() as db:
        run=db.get(AutopilotRun,run_id)
        if not run: raise HTTPException(404,'Production run not found.')
        if run.status not in ('completed','completed_with_warnings') or kind not in json.loads(run.state_json or '{}').get('output_files',[]):
            raise HTTPException(404,'This production output is unavailable.')
    filename,mime=names[kind];path=(ROOT/'autopilot'/str(run_id)/filename).resolve()
    if not path.is_relative_to(ROOT) or not path.is_file(): raise HTTPException(404,'Production output is missing.')
    return FileResponse(path,media_type=mime,filename=filename,content_disposition_type='inline' if kind in ('video','thumbnail') else 'attachment')


@router.get('/runs/{run_id}/chapters/{chapter_id}/files/{kind}')
def series_file(run_id: int, chapter_id: int, kind: str):
    names={'video':('video.mp4','video/mp4'),'subtitles':('subtitles.srt','application/x-subrip'),'thumbnail':('thumbnail.jpg','image/jpeg'),'manifest':('manifest.json','application/json'),'metadata':('metadata.json','application/json')}
    if kind not in names: raise HTTPException(404,'Unknown production output.')
    with Session() as db:
        run=db.get(AutopilotRun,run_id)
        if not run: raise HTTPException(404,'Production run not found.')
        items=json.loads(run.state_json or '{}').get('series_outputs',[])
        if run.status not in ('completed','completed_with_warnings') or not any(item.get('chapter_id')==chapter_id for item in items):
            raise HTTPException(404,'This chapter output is unavailable.')
    filename,mime=names[kind];path=(ROOT/'autopilot'/str(run_id)/'chapters'/str(chapter_id)/filename).resolve()
    if not path.is_relative_to(ROOT) or not path.is_file(): raise HTTPException(404,'Production output is missing.')
    return FileResponse(path,media_type=mime,filename=filename,content_disposition_type='inline' if kind in ('video','thumbnail') else 'attachment')


class ReestimateRequest(BaseModel):
    max_cost: str = Field(default='0',max_length=32)
    max_animated_seconds: float = Field(default=3600,ge=0,le=3600,allow_inf_nan=False)

@router.post('/runs/{run_id}/reestimate')
def reestimate_run(run_id: int, request: ReestimateRequest):
    """Refresh unqueued work without ever repeating a paid provider attempt."""
    from sqlalchemy import text
    try: budget=dollars_to_micros(request.max_cost)
    except ValueError as exc: raise HTTPException(400,str(exc)) from exc
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        run=db.get(AutopilotRun,run_id)
        if not run: raise HTTPException(404,'Production run not found.')
        if run.status not in ('blocked','failed','awaiting_authorization'):
            raise HTTPException(409,'Only a blocked, failed, or awaiting-approval run can be re-estimated.')
        state=json.loads(run.state_json or '{}')
        if state.get('job_ids') or run.stage in ('producing','packaging','planning_recovery','reference_queue'):
            raise HTTPException(409,'Existing or uncertain paid work must be reviewed before retrying; use Episode Studio or provider history.')
        reserved=state.get('planning_spent_micros',0)+state.get('reference_spent_micros',0)
        if budget<reserved: raise HTTPException(400,'The limit cannot be lower than prior planning and reference reservations.')
        settings=json.loads(run.settings_json)
        settings['max_cost_micros']=budget;settings['max_animated_seconds']=request.max_animated_seconds
        state.pop('approved_estimate_token',None);state.pop('estimate_token',None)
        # The Director authorization binds the budget; a changed limit needs a fresh approval.
        state.pop('planning_approved_token',None)
        state.pop('reference_approved_token',None)
        chapters=list(db.scalars(select(Chapter).where(Chapter.novel_id==run.novel_id)))
        if not chapters: run.stage='importing'
        elif any(not chapter.plan for chapter in chapters): run.stage='analyzing'
        elif run.stage in ('importing','analyzing','preparing','references_wait'):
            pass  # Resume the unfinished stage; never skip required work.
        elif run.stage.startswith('planning_'): run.stage='analyzing'
        elif run.stage.startswith('reference_'): run.stage='reference_estimate'
        elif any(chapter.id not in state.get('prepared_chapters',[]) for chapter in chapters): run.stage='preparing'
        else: run.stage='estimating'
        run.settings_json=json.dumps(settings);run.state_json=json.dumps(state,ensure_ascii=False)
        reference_active=run.stage=='references_wait' and bool(db.scalar(select(ReferenceGenerationJob.id).where(ReferenceGenerationJob.id.in_(state.get('reference_job_ids',[])),ReferenceGenerationJob.status.in_(['queued','running','finalizing'])).limit(1)))
        run.status='waiting' if reference_active else 'queued';run.error=None;run.cancel_requested=0
        db.commit();return public(run,db)
