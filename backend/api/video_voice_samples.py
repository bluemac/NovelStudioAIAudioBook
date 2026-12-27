"""Extract a user-selected clip from a user-uploaded video, locally."""
import asyncio
import math
import subprocess
import tempfile
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select, update
from ..database.db import Session
from ..models import Character
from ..services.references.video_frames import MAX_VIDEO_BYTES, ffmpeg_binary, validate_video_header

router=APIRouter()


def extract_clip(source: Path, output: Path, container: str, start: float, duration: float):
    args=[ffmpeg_binary(),'-nostdin','-v','error','-protocol_whitelist','file,pipe',
          '-f',container,'-ss',str(start),'-i',str(source),'-t',str(duration),
          '-map','0:a:0','-vn','-sn','-dn','-ac','1','-ar','24000','-c:a','pcm_s16le','-f','wav','-y',str(output)]
    try:
        subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True,timeout=180)
    except FileNotFoundError as exc: raise HTTPException(503,'FFmpeg is unavailable on the backend.') from exc
    except subprocess.TimeoutExpired as exc: raise HTTPException(422,'Audio extraction timed out. Try a shorter video.') from exc
    except subprocess.CalledProcessError as exc: raise HTTPException(422,'Could not extract audio. Check the video and selected time range.') from exc
    if not output.is_file() or output.stat().st_size<=44:raise HTTPException(422,'No audio was found in the selected time range.')
    return output.read_bytes()

@router.post('/api/characters/{character_id}/video-voice-sample')
async def video_voice_sample(character_id:int,file:UploadFile=File(...),authorized:bool=Form(...),start:float=Form(...),end:float=Form(...)):
    if not authorized:raise HTTPException(400,'Confirm you are authorized to use the video.')
    if not math.isfinite(start) or not math.isfinite(end) or start<0 or end<=start or end-start>60 or end>86400:
        raise HTTPException(400,'Choose a valid time range up to 60 seconds within the first 24 hours.')
    with Session() as db:
        if not db.get(Character,character_id):raise HTTPException(404,'Character not found.')
    with tempfile.TemporaryDirectory(prefix='novelstudio-voice-video-') as directory:
        source=Path(directory)/'input.video';output=Path(directory)/'sample.wav';total=0;header=b''
        with source.open('wb') as target:
            while chunk:=await file.read(1024*1024):
                total+=len(chunk)
                if total>MAX_VIDEO_BYTES:raise HTTPException(413,'Video exceeds the 2 GB upload limit.')
                if len(header)<16:header=(header+chunk)[:16]
                target.write(chunk)
        if not total:raise HTTPException(400,'Video file is empty.')
        container=validate_video_header(file.filename,header)
        data=await asyncio.to_thread(extract_clip,source,output,container,start,end-start)
        return Response(content=data,media_type='audio/wav',headers={'Cache-Control':'no-store','Content-Disposition':'attachment; filename="voice-sample.wav"'})

@router.post('/api/characters/{character_id}/auto-select-system-voice')
async def auto_select_system_voice(character_id:int, file:UploadFile=File(...), expected_revision:int=Form(...)):
    """Compare speech characteristics with available, free local system voices."""
    import os
    from .main import provider_selections
    from ..services.voice_matching import choose_system_voice
    if expected_revision<0:raise HTTPException(400,'Invalid character revision.')
    with Session() as db:
        character=db.get(Character,character_id)
        if not character:raise HTTPException(404,'Character not found.')
        if character.revision!=expected_revision:raise HTTPException(409,'Character changed; reload before selecting a voice.')
        provider=(character.voice_provider or provider_selections(db)['voice'] or os.environ.get('VOICE_PROVIDER','system')).lower()
        if provider!='system':raise HTTPException(400,'Choose the System speech provider before using local automatic selection.')
        used={row.voice_id for row in db.scalars(select(Character).where(Character.novel_id==character.novel_id,Character.id!=character_id)) if (row.voice_provider or provider)=='system'}
    data=await file.read(15*1024*1024+1)
    if len(data)>15*1024*1024 or not data.startswith(b'RIFF') or data[8:12]!=b'WAVE':
        raise HTTPException(400,'Use an extracted WAV sample smaller than 15 MB.')
    with tempfile.TemporaryDirectory(prefix='novelstudio-voice-compare-') as directory:
        path=Path(directory)/'sample.wav';path.write_bytes(data)
        try:voice=await asyncio.to_thread(choose_system_voice,path,used)
        except ValueError as exc:raise HTTPException(422,str(exc)) from exc
        except Exception as exc:raise HTTPException(503,'Could not compare local voices. Check system speech and FFmpeg configuration.') from exc
    with Session() as db:
        changed=db.execute(update(Character).where(Character.id==character_id,Character.revision==expected_revision).values(voice_id=voice,voice_provider='system',revision=Character.revision+1))
        if not changed.rowcount:db.rollback();raise HTTPException(409,'Character changed during comparison; reload and try again.')
        db.commit()
    return {'character_id':character_id,'voice_id':voice,'provider':'system','revision':expected_revision+1}

@router.get('/api/characters/{character_id}/transcription-voice-suggestion')
def transcription_voice_suggestion(character_id:int,transcription_id:int,chapter_id:int):
    import json
    from ..models import Chapter, VideoTranscription
    from ..schemas import Plan
    from ..services.characters import name_index, normalize_name
    from ..services.dialogue_clip_matching import find_dialogue_clips
    with Session() as db:
        character=db.get(Character,character_id);job=db.get(VideoTranscription,transcription_id);chapter=db.get(Chapter,chapter_id)
        if not character or not job or not chapter or job.novel_id!=character.novel_id or chapter.novel_id!=character.novel_id:raise HTTPException(404,'Character, transcript, or chapter not found in this novel.')
        if job.status!='completed':raise HTTPException(409,'Wait for transcription to complete.')
        if not job.timings_json:raise HTTPException(409,'This transcript has no timestamps. Transcribe the video again to enable clip suggestions.')
        if not chapter.plan:raise HTTPException(409,'Analyze and review the chapter dialogue before finding character clips.')
        try:timings=json.loads(job.timings_json);plan=Plan.model_validate_json(chapter.plan)
        except (ValueError,TypeError):raise HTTPException(409,'The transcript timings or production plan are invalid.')
        if not isinstance(timings,list):raise HTTPException(409,'The transcript timings are invalid.')
        index=name_index(db,character.novel_id,chapter.number)
        dialogue=[]
        for scene in plan.scenes:
            for segment in scene.segments:
                if segment.kind!='dialogue' or segment.speaker_needs_review or segment.director_needs_review:continue
                ids=index.get(normalize_name(segment.speaker),set())
                if len(ids)==1:dialogue.append({'character_id':next(iter(ids)),'text':segment.text})
        match=find_dialogue_clips(timings,dialogue).get(character_id)
        return {'character_id':character_id,'transcription_id':job.id,'chapter_id':chapter.id,'filename':job.filename,'suggestion':match}
