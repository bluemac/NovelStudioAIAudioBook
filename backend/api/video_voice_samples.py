"""Extract a user-selected clip from a user-uploaded video, locally."""
import asyncio
import math
import subprocess
import tempfile
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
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
