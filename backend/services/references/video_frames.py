"""Extract visual reference candidates from an uploaded local video only."""
import os
import re
import shutil
import subprocess
from pathlib import Path
from fastapi import HTTPException

MAX_VIDEO_BYTES=2*1024*1024*1024
MAX_FRAMES=300

def ffmpeg_binary():
    configured=os.environ.get('FFMPEG')
    if configured:return configured
    found=shutil.which('ffmpeg')
    if found:return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError,RuntimeError,OSError):
        raise HTTPException(503,'Install FFmpeg or configure FFMPEG on the backend.')

def validate_video_header(name,header):
    suffix=Path(name or '').suffix.lower()
    if suffix in ('.mp4','.mov','.m4v') and len(header)>=12 and header[4:8]==b'ftyp': return 'mov'
    if suffix in ('.mkv','.webm') and header.startswith(b'\x1a\x45\xdf\xa3'): return 'matroska'
    raise HTTPException(400,'Upload a valid MP4, MOV, MKV, or WebM video.')

def extract_frames(source,folder,container,max_frames):
    if not 1<=max_frames<=MAX_FRAMES: raise ValueError('Invalid frame limit')
    binary=ffmpeg_binary()
    # Read container metadata without decoding or extracting its audio. When
    # duration is available, distribute candidates across the whole video.
    try:
        probe=subprocess.run([binary,'-nostdin','-hide_banner','-protocol_whitelist','file,pipe',
                              '-f',container,'-i',str(source)],stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=30,check=False)
        match=re.search(rb'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)',probe.stderr)
        duration=(int(match[1])*3600+int(match[2])*60+float(match[3])) if match else 0
    except FileNotFoundError as exc: raise HTTPException(503,'FFmpeg is unavailable on the backend.') from exc
    except subprocess.TimeoutExpired as exc: raise HTTPException(422,'Reading video metadata timed out.') from exc
    if duration>0:
        graph=f'fps={max_frames/duration:.10f},scale=1280:720:force_original_aspect_ratio=decrease'
    else:
        # Some containers omit duration. Fall back to scene changes and an
        # interval, but report that the frame limit may cover only the start.
        graph="select='eq(n,0)+gt(scene,0.18)+gte(t-prev_selected_t,30)',scale=1280:720:force_original_aspect_ratio=decrease"
    args=[binary,'-nostdin','-v','error','-protocol_whitelist','file,pipe',
          '-f',container,'-i',str(source),'-map','0:v:0','-an','-sn','-dn',
          '-vf',graph,'-fps_mode','vfr','-frames:v',str(max_frames),str(folder/'frame-%04d.png')]
    try: subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True,timeout=900)
    except FileNotFoundError as exc: raise HTTPException(503,'FFmpeg is unavailable on the backend.') from exc
    except subprocess.TimeoutExpired as exc: raise HTTPException(422,'Frame extraction timed out. Try a shorter video.') from exc
    except subprocess.CalledProcessError as exc: raise HTTPException(422,'Could not extract frames from the uploaded video.') from exc
    frames=sorted(folder.glob('frame-*.png'))
    if not frames:raise HTTPException(422,'No video frames were found.')
    return frames
