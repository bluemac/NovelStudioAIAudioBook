"""Local API for creating and monitoring durable Autopilot runs."""
import hashlib
import json
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from ..database.db import Session
from ..models import AutopilotRun, Novel
from ..services.autopilot.production import public
from ..services.imports import parse_epub_preview, parse_pdf_preview

router = APIRouter(prefix='/api/autopilot', tags=['Autopilot'])

@router.post('/runs', status_code=202)
async def create_run(title: str = Form(...), text: str = Form(''), style: str = Form('cinematic anime fantasy'),
                     mode: Literal['economy','cinematic','full'] = Form('cinematic'),
                     output: Literal['single','series'] = Form('single'),
                     resolution: Literal['720p','1080p','4k'] = Form('1080p'),
                     simulate: bool = Form(True), file: UploadFile | None = File(None)):
    title=title.strip(); style=style.strip()
    if not 1 <= len(title) <= 200 or not 1 <= len(style) <= 100:
        raise HTTPException(400,'Enter a project title and visual style within the length limits.')
    warnings=[]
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
            text='\n\n'.join(section['text'] for section in parse_epub_preview(content))
            warnings.append('EPUB text was extracted in reading order; formatting is not preserved.')
        else:
            extracted=parse_pdf_preview(content)
            text='\n\n'.join(section['text'] for section in extracted['sections'])
            if extracted['skipped_pages']: warnings.append('Unreadable or skipped PDF pages: '+', '.join(map(str,extracted['skipped_pages'])))
            warnings.append('PDF text was extracted page by page; review its reading order.')
    if not text.strip() or len(text)>4_000_000: raise HTTPException(400,'Provide 1 to 4,000,000 characters of story text.')
    settings={'style':style,'mode':mode,'output':output,'resolution':resolution,'simulate':simulate}
    with Session() as db:
        novel=Novel(title=title,style=style);db.add(novel);db.flush()
        run=AutopilotRun(novel_id=novel.id,source_text=text,source_hash=hashlib.sha256(text.encode()).hexdigest(),settings_json=json.dumps(settings),state_json=json.dumps({'warnings':warnings}),stage='importing',status='queued',progress=0,cancel_requested=0)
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
        if run.status in ('queued','running','waiting'):
            run.cancel_requested=1
            if run.status=='queued': run.status='cancelled';run.stage='cancelled'
            db.commit()
        return public(run,db)

@router.post('/runs/{run_id}/retry')
def retry_run(run_id: int):
    with Session() as db:
        run=db.get(AutopilotRun,run_id)
        if not run: raise HTTPException(404,'Production run not found.')
        if run.status!='failed': raise HTTPException(409,'Only failed runs can be retried.')
        if run.stage=='producing': raise HTTPException(409,'Review and retry failed episode jobs in Episode Studio; paid submissions are not repeated automatically.')
        run.status='queued';run.error=None;run.cancel_requested=0;db.commit();return public(run,db)
