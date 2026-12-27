"""Local, user-provided video speech transcription; no provider API calls."""
import os
import json
import math
import subprocess
import tempfile
import uuid
from pathlib import Path
from sqlalchemy import select, text
from ..database.db import ROOT, Session
from ..models import VideoTranscription
from .references.video_frames import ffmpeg_binary

MAX_TRANSCRIPT_CHARS=2_000_000

def claim_transcription():
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        job=db.scalar(select(VideoTranscription).where(VideoTranscription.status=='queued').order_by(VideoTranscription.id).limit(1))
        if not job:return None
        job.status='running';job.error=None;identifier=job.id;db.commit();return identifier

def audio_to_text(source,output,*,timings=None):
    # Only audio is decoded. The temporary WAV belongs to the uploaded video and
    # is removed when this request completes; no music is added to output.
    args=[ffmpeg_binary(),'-nostdin','-v','error','-protocol_whitelist','file,pipe',
          '-i',str(source),'-map','0:a:0','-vn','-sn','-dn','-ac','1','-ar','16000','-c:a','pcm_s16le','-y',str(output)]
    subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True,timeout=3600)
    # Avoid oversubscribing CPU math libraries on local Macs.
    os.environ['OPENBLAS_NUM_THREADS']=os.environ.get('NOVELSTUDIO_TRANSCRIPTION_THREADS','1')
    os.environ['OMP_NUM_THREADS']=os.environ.get('NOVELSTUDIO_TRANSCRIPTION_THREADS','1')
    from faster_whisper import WhisperModel
    model_name=os.environ.get('NOVELSTUDIO_TRANSCRIPTION_MODEL','base')
    # The first use downloads public model weights into persistent storage.
    model=WhisperModel(model_name,device='cpu',compute_type='int8',download_root=str(ROOT/'models'/'whisper'))
    segments,_info=model.transcribe(str(output),beam_size=5,vad_filter=True)
    parts=[];length=0
    for segment in segments:
        value=segment.text.strip()
        if value:
            length+=len(value)+1
            if length>MAX_TRANSCRIPT_CHARS:raise ValueError('Transcript too long; use shorter videos.')
            parts.append(value)
            if timings is not None:
                start,end=float(segment.start),float(segment.end)
                if math.isfinite(start) and math.isfinite(end) and 0<=start<end<=86400:
                    timings.append({'start':start,'end':end,'text':value})
    if not parts:raise ValueError('No speech was detected in the video.')
    return '\n'.join(parts)

def execute_transcription(identifier):
    with Session() as db:
        job=db.get(VideoTranscription,identifier)
        if not job or job.status!='running':return
        path=ROOT/(job.source_path or '');purpose=job.purpose
    transcript=None;timings=[];cast_path=None;cast_groups=None
    try:
        if path.is_symlink() or not path.resolve().is_relative_to((ROOT/'transcriptions').resolve()) or not path.is_file():raise ValueError('Uploaded video is unavailable.')
        with tempfile.TemporaryDirectory(prefix='novelstudio-transcript-') as directory:
            audio=Path(directory)/'speech.wav'
            transcript=audio_to_text(path,audio,timings=timings)
            if purpose=='cast':
                from .cast_grouping import group_speech
                cast_groups=group_speech(audio,timings)
                folder=ROOT/'cast-audio'
                if folder.is_symlink() or not folder.resolve().is_relative_to(ROOT):raise ValueError('Cast audio storage is unavailable.')
                folder.mkdir(mode=0o700,parents=True,exist_ok=True)
                cast_path=folder/(uuid.uuid4().hex+'.wav')
                # Copy across filesystems, then publish only after a complete copy.
                import shutil
                with audio.open('rb') as source,cast_path.open('xb') as target:shutil.copyfileobj(source,target)
                os.chmod(cast_path,0o600)
        error=None
    except ImportError:
        error='Local transcription is not installed. Install faster-whisper and restart the worker.'
    except subprocess.TimeoutExpired:
        error='Audio extraction timed out. Try a shorter video.'
    except subprocess.CalledProcessError:
        error='Could not extract audio. Check that the video contains a supported audio track.'
    except Exception as exc:
        error=str(exc) if type(exc) is ValueError else 'Transcription failed. Check the local model, network for the first download, and available storage.'
    with Session() as db:
        job=db.get(VideoTranscription,identifier)
        if not job or job.status!='running':
            if cast_path:cast_path.unlink(missing_ok=True)
            return
        job.error=error;job.status='failed' if error else 'completed'
        if not error:
            job.transcript=transcript;job.timings_json=json.dumps(timings,ensure_ascii=False);job.source_path=None
            if cast_path:
                job.cast_audio_path=str(cast_path.relative_to(ROOT));job.cast_groups_json=json.dumps(cast_groups,ensure_ascii=False);job.cast_assignments_json='{}'
        db.commit()
    if error and cast_path:
        try:cast_path.unlink(missing_ok=True)
        except OSError:pass
    if not error:
        try:path.unlink(missing_ok=True)
        except OSError:pass
