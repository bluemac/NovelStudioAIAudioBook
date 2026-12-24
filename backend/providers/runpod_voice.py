"""Guarded RunPod MiniMax speech transport; not yet selectable in the app."""
from __future__ import annotations
import logging
import math
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from typing import Callable
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, model_validator
from . import media
from .http_safety import require_identity_encoding
from .runpod_image import RunpodImageProvider, JOB_ID
from .voice import MAX_BYTES, validate_wav
from ..jobs.retry import safe_read
from ..services.costing.budget import paid_generation_enabled, configured_monthly_limit, dollars_to_micros

ENDPOINT='minimax-speech-02-hd'
VOICE_ID=re.compile(r'[A-Za-z0-9_-]{1,100}\Z')
DIRECT_PREFIX='runpod:'
EMOTIONS={'anger':'angry','fear':'fearful','sadness':'sad','excitement':'happy','surprise':'surprised'}
logging.getLogger('httpx').setLevel(logging.WARNING)  # Signed download URLs are private.

def resolve_voice_id(voice:str,voice_map:dict[str,str]) -> str | None:
    mapped=voice_map.get(voice)
    if mapped:return mapped
    if isinstance(voice,str) and voice.startswith(DIRECT_PREFIX):
        direct=voice[len(DIRECT_PREFIX):]
        if len(direct)<=93 and VOICE_ID.fullmatch(direct):return direct
    return None

class RunpodVoiceSettings(BaseModel):
    voice_map:dict[str,str]
    micros_per_1000_characters:int=Field(gt=0,le=1_000_000_000_000)

    @model_validator(mode='after')
    def valid_mapping(self):
        if set(self.voice_map)!=set(media.VOICES) or any(not VOICE_ID.fullmatch(value) for value in self.voice_map.values()):
            raise ValueError('Configure all shared RunPod voice IDs')
        return self

    def estimate_segment_micros(self,text:str)->int:
        if not text.strip() or len(text)>5000:raise ValueError('RunPod speech segments must contain 1 to 5000 characters')
        units=len(text.encode('utf-16-le','surrogatepass'))//2
        amount=(units*self.micros_per_1000_characters+999)//1000
        if amount>1_000_000_000_000:raise ValueError('Speech estimate is too large')
        return amount

def configured_runpod_voice():
    configured_monthly_limit()
    try:mapping=json.loads(os.environ.get('RUNPOD_VOICE_MAP','{}'))
    except (TypeError,ValueError) as exc:raise ValueError('RUNPOD_VOICE_MAP must be a JSON object') from exc
    return RunpodVoiceSettings(voice_map=mapping,micros_per_1000_characters=dollars_to_micros(os.environ.get('RUNPOD_VOICE_COST_PER_1000_CHARACTERS_USD','0')))


def safe_audio_url(value):
    if not isinstance(value,str) or len(value)>8192:return False
    try:
        url=urlsplit(value)
        return (url.scheme=='https' and url.hostname=='audio.runpod.ai' and url.port in (None,443)
                and not url.username and not url.password and not url.fragment and url.path.startswith('/')
                and not url.path.startswith('//'))
    except ValueError:return False


def convert_mp3_to_wav(source:Path, destination:Path, check_cancel:Callable[[],None]):
    """Convert a local provider response; inputs cannot reference network media."""
    command=[os.environ.get('FFMPEG','ffmpeg'),'-nostdin','-loglevel','error','-n','-protocol_whitelist','file,pipe',
        '-f','mp3','-i',str(source),'-t','600','-fs',str(MAX_BYTES),'-ac','1','-ar','24000','-c:a','pcm_s16le',str(destination)]
    process=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    deadline=time.monotonic()+180
    try:
        while True:
            check_cancel()
            if time.monotonic()>=deadline:raise TimeoutError('Voice conversion timed out')
            try:process.communicate(timeout=1);break
            except subprocess.TimeoutExpired:pass
        if process.returncode:raise RuntimeError('Could not decode RunPod speech')
    finally:
        if process.poll() is None:
            process.terminate()
            try:process.communicate(timeout=3)
            except subprocess.TimeoutExpired:process.kill();process.communicate()


class RunpodVoiceProvider:
    def __init__(self, voice_map:dict[str,str], timeout:float=600):
        if not isinstance(voice_map,dict) or not voice_map or any(not isinstance(k,str) or not isinstance(v,str) or not VOICE_ID.fullmatch(v) for k,v in voice_map.items()):
            raise ValueError('Configure licensed RunPod voice IDs')
        if not 1<=timeout<=3600:raise ValueError('Invalid RunPod voice timeout')
        self.voice_map,self.timeout=dict(voice_map),timeout

    def synthesize(self,text:str,voice:str,output:Path,emotion:str,speed:float,check_cancel:Callable[[],None], *,
                   authorize:Callable[[],bool] | None=None,remote_id:str | None=None,
                   on_submitted:Callable[[str],None] | None=None,on_response:Callable[[dict],None] | None=None):
        if not paid_generation_enabled():raise RuntimeError('Paid voice generation is disabled')
        if not isinstance(text,str) or not text.strip() or len(text)>5000:raise ValueError('RunPod speech segments must contain 1 to 5000 characters')
        if not 0.65<=speed<=1.5:raise ValueError('Invalid RunPod speech speed')
        voice_id=resolve_voice_id(voice,self.voice_map)
        if not voice_id:raise ValueError('No licensed RunPod voice is assigned')
        key=os.environ.get('RUNPOD_API_KEY','')
        if not key:raise RuntimeError('RUNPOD_API_KEY is not configured on the worker')
        if remote_id is not None and not JOB_ID.fullmatch(remote_id):raise ValueError('Invalid RunPod job ID')
        if remote_id is None and (authorize is None or on_submitted is None):raise RuntimeError('A reserved voice request and durable submission callback are required')
        if on_response is None:raise RuntimeError('A durable response callback is required')
        if output.exists() or output.is_symlink():raise RuntimeError('Voice output already exists; review the temporary file')
        body={'input':{'prompt':text,'voice_id':voice_id,'speed':speed,'volume':1,'pitch':0,
                       'emotion':EMOTIONS.get(emotion.lower(),'neutral'),'english_normalization':False}}
        check_cancel();base=f'https://api.runpod.ai/v2/{ENDPOINT}';headers={'Authorization':'Bearer '+key}
        job_id=remote_id;completed=False
        with httpx.Client(timeout=30,trust_env=False,follow_redirects=False) as client:
            try:
                if job_id is None:
                    if authorize() is not True:raise RuntimeError('Paid voice request was not authorized')
                    result=RunpodImageProvider._json(client,'POST',base+'/run',headers=headers,json=body)
                    candidate=result.get('id')
                    if not isinstance(candidate,str) or not JOB_ID.fullmatch(candidate):raise RuntimeError('RunPod voice submission outcome is uncertain')
                    job_id=candidate;on_submitted(job_id)
                deadline=time.monotonic()+self.timeout
                while time.monotonic()<deadline:
                    check_cancel()
                    status=safe_read(lambda:RunpodImageProvider._json(client,'GET',base+'/status/'+job_id,headers=headers),
                        check_cancel,time.sleep,'RunPod voice status check failed; charges may still apply')
                    state=status.get('status')
                    if state=='COMPLETED':
                        completed=True;result=status.get('output')
                        if not isinstance(result,dict):raise RuntimeError('RunPod returned an invalid speech result')
                        cost=result.get('cost')
                        if isinstance(cost,bool) or not isinstance(cost,(int,float)) or not math.isfinite(cost) or not 0<=cost<=1_000_000:cost=None
                        on_response({'cost':cost})
                        url=result.get('result')
                        if not safe_audio_url(url):raise RuntimeError('RunPod returned an unsupported audio location')
                        with client.stream('GET',url,headers={'Accept-Encoding':'identity'}) as download:
                            download.raise_for_status();require_identity_encoding(download,'RunPod speech')
                            chunks=[];size=0
                            for chunk in download.iter_bytes():
                                check_cancel();size+=len(chunk)
                                if size>MAX_BYTES:raise RuntimeError('RunPod speech exceeds the size limit')
                                chunks.append(chunk)
                        data=b''.join(chunks)
                        if not data:raise RuntimeError('RunPod returned empty speech')
                        with tempfile.TemporaryDirectory(prefix='novelstudio-runpod-voice-',dir=output.parent) as directory:
                            folder=Path(directory);source=folder/'speech.mp3';converted=folder/'speech.wav'
                            source.write_bytes(data);convert_mp3_to_wav(source,converted,check_cancel)
                            with converted.open('rb') as stream:wav=stream.read(MAX_BYTES+1)
                            # Reject output near the FFmpeg file cap rather than
                            # silently accepting a potentially truncated segment.
                            if len(wav)>=MAX_BYTES-65536:raise RuntimeError('Converted speech exceeds the size limit; split this segment')
                            validate_wav(wav);check_cancel()
                            created=False
                            try:
                                with output.open('xb') as destination:created=True;destination.write(wav)
                            except BaseException:
                                if created:output.unlink(missing_ok=True)
                                raise
                        return
                    if state in ('FAILED','CANCELLED','TIMED_OUT'):
                        completed=True;raise RuntimeError(f'RunPod voice job ended with status {state}')
                    if state not in ('IN_QUEUE','IN_PROGRESS'):raise RuntimeError('RunPod returned an unrecognized voice status')
                    time.sleep(1)
                raise TimeoutError('RunPod voice job timed out; charges may still apply')
            except InterruptedError:
                if job_id and not completed:
                    try:RunpodImageProvider._json(client,'POST',base+'/cancel/'+job_id,headers=headers)
                    except (httpx.HTTPError,RuntimeError):pass
                raise
