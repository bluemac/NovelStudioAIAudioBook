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
          'error':job.error,'created_at':job.created_at.isoformat(),'purpose':job.purpose,'has_timings':bool(job.timings_json and job.timings_json!='[]')}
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
async def create_transcription(novel_id:int,file:UploadFile=File(...),authorized:bool=Form(...),cast_review:bool=Form(False)):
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
            job=VideoTranscription(novel_id=novel_id,filename=filename,source_path=str(path.relative_to(ROOT)),status='queued',purpose='cast' if cast_review else 'transcript')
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
        paths=[(ROOT/job.source_path,ROOT/'transcriptions')] if job.source_path else []
        if job.cast_audio_path:paths.append((ROOT/job.cast_audio_path,ROOT/'cast-audio'))
        db.delete(job);db.commit()
    for path,folder in paths:
        try:
            if not folder.is_symlink() and folder.resolve().is_relative_to(ROOT) and not path.is_symlink() and path.resolve().is_relative_to(folder.resolve()):path.unlink(missing_ok=True)
        except OSError:pass
    return Response(status_code=204)

@router.get('/api/video-transcriptions/{identifier}/cast-review')
def get_cast_review(identifier:int):
    import json
    with Session() as db:
        job=db.get(VideoTranscription,identifier)
        if not job or job.purpose!='cast':raise HTTPException(404,'Cast review not found.')
        data=public(job)
        if job.status=='completed':
            from ..models import Chapter
            from ..schemas import Plan
            from ..services.characters import name_index, normalize_name
            from ..services.dialogue_clip_matching import find_dialogue_clips
            data['result']=json.loads(job.cast_groups_json or '{}')
            data['assignments']=json.loads(job.cast_assignments_json or '{}')
            dialogue=[]
            for chapter in db.scalars(select(Chapter).where(Chapter.novel_id==job.novel_id,Chapter.plan.is_not(None)).order_by(Chapter.number).limit(200)):
                try:plan=Plan.model_validate_json(chapter.plan)
                except ValueError:continue
                index=name_index(db,job.novel_id,chapter.number)
                for scene in plan.scenes:
                    for segment in scene.segments:
                        if segment.kind!='dialogue' or segment.speaker_needs_review or segment.director_needs_review:continue
                        ids=index.get(normalize_name(segment.speaker),set())
                        if len(ids)==1:dialogue.append({'character_id':next(iter(ids)),'text':segment.text})
            clips=find_dialogue_clips(json.loads(job.timings_json or '[]'),dialogue)
            suggestions={}
            for character_id,clip in clips.items():
                matching=[group['id'] for group in data['result'].get('groups',[]) if any(segment['start']<clip['end'] and clip['start']<segment['end'] for segment in group['segments'])]
                if len(matching)==1:suggestions.setdefault(str(matching[0]),[]).append(character_id)
            data['suggestions']={group:ids[0] for group,ids in suggestions.items() if len(ids)==1}
        return data

from typing import Literal
from pydantic import BaseModel,Field
class CastAssignment(BaseModel):
    character_id:int|Literal['narrator']|None=Field(default=None)


@router.put('/api/video-transcriptions/{identifier}/cast-review/groups/{group_id}')
def assign_cast_group(identifier:int,group_id:int,data:CastAssignment):
    import json
    from ..models import Character
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'));job=db.get(VideoTranscription,identifier)
        if not job or job.purpose!='cast':raise HTTPException(404,'Cast review not found.')
        if job.status!='completed':raise HTTPException(409,'Wait for cast analysis to finish.')
        result=json.loads(job.cast_groups_json or '{}');groups=result.get('groups',[])
        if not any(group.get('id')==group_id for group in groups):raise HTTPException(404,'Voice group not found.')
        if data.character_id is not None and data.character_id!='narrator':
            if data.character_id<=0:raise HTTPException(400,'Choose a valid character or narrator.')
            character=db.get(Character,data.character_id)
            if not character or character.novel_id!=job.novel_id:raise HTTPException(400,'Choose a character from this novel.')
        assignments=json.loads(job.cast_assignments_json or '{}')
        if data.character_id is None:assignments.pop(str(group_id),None)
        else:assignments[str(group_id)]=data.character_id
        job.cast_assignments_json=json.dumps(assignments);db.commit();return {'group_id':group_id,'character_id':data.character_id}

@router.get('/api/video-transcriptions/{identifier}/cast-review/groups/{group_id}/clips/{index}')
def cast_group_clip(identifier:int,group_id:int,index:int):
    import io,json,wave
    from fastapi.responses import Response
    with Session() as db:
        job=db.get(VideoTranscription,identifier)
        if not job or job.purpose!='cast' or job.status!='completed' or not job.cast_audio_path:raise HTTPException(404,'Cast audio not found.')
        groups=json.loads(job.cast_groups_json or '{}').get('groups',[])
        group=next((value for value in groups if value.get('id')==group_id),None)
        if not group or index<0 or index>=len(group.get('segments',[])):raise HTTPException(404,'Voice clip not found.')
        clip=group['segments'][index];path=ROOT/job.cast_audio_path
        folder=ROOT/'cast-audio'
        if folder.is_symlink() or not folder.resolve().is_relative_to(ROOT) or path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()) or not path.is_file():raise HTTPException(404,'Cast audio is unavailable.')
    try:
        with wave.open(str(path),'rb') as source:
            rate=source.getframerate();start=max(0,int(clip['start']*rate));end=min(source.getnframes(),int(clip['end']*rate))
            if not start<end or end-start>rate*60:raise ValueError('Invalid clip')
            source.setpos(start);frames=source.readframes(end-start)
            buffer=io.BytesIO()
            with wave.open(buffer,'wb') as output:
                output.setnchannels(source.getnchannels());output.setsampwidth(source.getsampwidth());output.setframerate(rate);output.writeframes(frames)
        return Response(content=buffer.getvalue(),media_type='audio/wav',headers={'Cache-Control':'no-store'})
    except (OSError,wave.Error,ValueError,KeyError) as exc:raise HTTPException(404,'Voice clip is unavailable.') from exc
