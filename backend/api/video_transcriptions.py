"""Queue user-provided videos for local speech-to-text."""
import uuid
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from sqlalchemy import select, text
from ..database.db import ROOT, Session
from ..models import Novel, VideoTranscription
from ..services.references.video_frames import MAX_VIDEO_BYTES, validate_video_header

router=APIRouter()

def public(job,include_text=False):
    data={'id':job.id,'novel_id':job.novel_id,'filename':job.filename,'status':job.status,
          'error':job.error,'created_at':job.created_at.isoformat(),'has_timings':bool(job.timings_json and job.timings_json!='[]')}
    if include_text:data['transcript']=job.transcript
    return data

@router.get('/api/novels/{novel_id}/video-transcriptions')
def list_transcriptions(novel_id:int):
    with Session() as db:
        if not db.get(Novel,novel_id):raise HTTPException(404,'Novel not found')
        return [public(job) for job in db.scalars(select(VideoTranscription).where(VideoTranscription.novel_id==novel_id).order_by(VideoTranscription.id.desc()).limit(100))]

@router.get('/api/video-transcriptions/{identifier}')
def get_transcription(identifier:int):
    with Session() as db:
        job=db.get(VideoTranscription,identifier)
        if not job:raise HTTPException(404,'Transcription not found')
        return public(job,True)

@router.post('/api/novels/{novel_id}/video-transcriptions',status_code=202)
async def create_transcription(novel_id:int,file:UploadFile=File(...),authorized:bool=Form(...)):
    if not authorized:raise HTTPException(400,'Confirm you are authorized to transcribe the video.')
    with Session() as db:
        if not db.get(Novel,novel_id):raise HTTPException(404,'Novel not found')
    folder=ROOT/'transcriptions';folder.mkdir(parents=True,exist_ok=True)
    path=folder/(uuid.uuid4().hex+'.video');saved=False;total=0;header=b''
    try:
        with path.open('xb') as out:
            while chunk:=await file.read(1024*1024):
                total+=len(chunk)
                if total>MAX_VIDEO_BYTES:raise HTTPException(413,'Video exceeds the 2 GB upload limit.')
                if len(header)<16:header=(header+chunk)[:16]
                out.write(chunk)
        if not total:raise HTTPException(400,'Video file is empty.')
        validate_video_header(file.filename,header)
        filename=Path(file.filename or 'Video').name[:200] or 'Video'
        with Session() as db:
            if not db.get(Novel,novel_id):raise HTTPException(404,'Novel not found')
            job=VideoTranscription(novel_id=novel_id,filename=filename,source_path=str(path.relative_to(ROOT)),status='queued')
            db.add(job);db.commit();saved=True;return public(job)
    finally:
        if not saved:path.unlink(missing_ok=True)

@router.post('/api/video-transcriptions/{identifier}/retry')
def retry_transcription(identifier:int):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'));job=db.get(VideoTranscription,identifier)
        if not job:raise HTTPException(404,'Transcription not found')
        if job.status!='failed' or not job.source_path:raise HTTPException(409,'Only a failed transcription with its source can be retried')
        job.status='queued';job.error=None;db.commit();return public(job)

@router.delete('/api/video-transcriptions/{identifier}',status_code=204)
def delete_transcription(identifier:int):
    from fastapi import Response
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'));job=db.get(VideoTranscription,identifier)
        if not job:raise HTTPException(404,'Transcription not found')
        if job.status in ('queued','running'):raise HTTPException(409,'A queued or running transcription cannot be removed')
        path=ROOT/job.source_path if job.source_path else None
        db.delete(job);db.commit()
    if path:
        try:
            if not path.is_symlink() and path.resolve().is_relative_to((ROOT/'transcriptions').resolve()):path.unlink(missing_ok=True)
        except OSError:pass
    return Response(status_code=204)
