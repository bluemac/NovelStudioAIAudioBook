"""Guarded RunPod Hailuo image-to-video transport; not yet exposed in the UI.

The caller must reserve and persist an attempt before submitting and persist the
remote ID before polling. No billable POST is ever retried automatically.
"""
from __future__ import annotations
import base64
import io
import json
import logging
import math
import os
from pathlib import Path
import re
import time
from typing import Callable
from urllib.parse import urlsplit

import httpx
from PIL import Image
from ..http_safety import require_identity_encoding
from ..runpod_image import RunpodImageProvider, JOB_ID
from ..runpod_limits import MAX_REFERENCE_BYTES
from .local_http import validate_image, probe_video, MAX_VIDEO_BYTES
from ...services.costing.budget import paid_generation_enabled
from ...jobs.retry import safe_read

ENDPOINT='minimax-hailuo-2-3-fast'
# HTTPX logs full request URLs at INFO, including signed download query strings.
logging.getLogger('httpx').setLevel(logging.WARNING)


class RunpodVideoError(RuntimeError):
    """Fixed diagnostics safe to persist without provider payloads or signed URLs."""
    MESSAGES={
        'invalid_result':'RunPod returned an invalid video result',
        'unsupported_location':'RunPod returned an unsupported video location',
        'download_failed':'RunPod video download failed',
        'invalid_media':'RunPod returned an invalid MP4',
        'video_validation':'RunPod video failed local duration or media validation',
    }
    def __init__(self,code):
        self.code=code if code in self.MESSAGES else 'invalid_result'
        super().__init__(self.MESSAGES[self.code])


def safe_video_url(value: str) -> bool:
    if not isinstance(value,str) or len(value)>8192:return False
    try:
        url=urlsplit(value)
        # The model API currently returns image.runpod.ai for some MP4s even
        # though its examples show video.runpod.ai. Allow only exact RunPod
        # asset hosts; redirects and credentials remain disallowed.
        return (url.scheme=='https' and url.hostname in ('video.runpod.ai','image.runpod.ai') and url.port in (None,443)
                and not url.username and not url.password and not url.fragment and url.path.startswith('/')
                and not url.path.startswith('//'))
    except ValueError:return False


class RunpodHailuoProvider:
    def __init__(self, timeout:float=900, *, go_fast:bool=True):
        if not isinstance(go_fast,bool):raise ValueError('go_fast must be boolean')
        self.go_fast=go_fast
        if not 1<=timeout<=3600:raise ValueError('Invalid RunPod video timeout')
        self.timeout=timeout

    def generate(self, image:Path, prompt:str, duration:int, output:Path, check_cancel:Callable[[],None], *,
                 authorize:Callable[[],bool] | None=None, remote_id:str | None=None,
                 on_submitted:Callable[[str],None] | None=None, on_response:Callable[[dict],None] | None=None):
        if not paid_generation_enabled():raise RuntimeError('Paid video generation is disabled')
        if not isinstance(prompt,str) or not 0<len(prompt.strip())<=2000 or duration not in (6,10):
            raise ValueError('RunPod video requires a prompt and 6 or 10 seconds')
        if output.resolve()==image.resolve():raise ValueError('Video output must differ from source image')
        key=os.environ.get('RUNPOD_API_KEY','')
        if not key:raise RuntimeError('RUNPOD_API_KEY is not configured on the worker')
        if remote_id is not None and not JOB_ID.fullmatch(remote_id):raise ValueError('Invalid RunPod job ID')
        if remote_id is None and (authorize is None or on_submitted is None):
            raise RuntimeError('A reserved video request and durable submission callback are required')
        if on_response is None:raise RuntimeError('A durable response callback is required')
        body=None
        if remote_id is None:
            data=validate_image(image)
            if len(data)>MAX_REFERENCE_BYTES:raise ValueError('RunPod video input must be at most 6 MiB')
            with Image.open(io.BytesIO(data)) as source:
                width,height=source.size
                if min(width,height)<300 or not 0.4<=width/height<=2.5:
                    raise ValueError('RunPod video image must have a short side of at least 300px and an aspect ratio between 2:5 and 5:2')
            body={'input':{'prompt':prompt,'image':base64.b64encode(data).decode('ascii'),'duration':duration,
                           'enable_prompt_expansion':False,'go_fast':self.go_fast}}
            if len(json.dumps(body,ensure_ascii=True).encode())>9_500_000:raise ValueError('RunPod video request is too large')
        check_cancel();base=f'https://api.runpod.ai/v2/{ENDPOINT}';headers={'Authorization':'Bearer '+key}
        job_id=remote_id;completed=False
        with httpx.Client(timeout=30,trust_env=False,follow_redirects=False) as client:
            try:
                if job_id is None:
                    if authorize() is not True:raise RuntimeError('Paid video request was not authorized')
                    response=RunpodImageProvider._json(client,'POST',base+'/run',headers=headers,json=body)
                    candidate=response.get('id')
                    if not isinstance(candidate,str) or not JOB_ID.fullmatch(candidate):raise RuntimeError('RunPod video submission outcome is uncertain')
                    job_id=candidate;on_submitted(job_id)
                deadline=time.monotonic()+self.timeout
                while time.monotonic()<deadline:
                    check_cancel()
                    status=safe_read(lambda:RunpodImageProvider._json(client,'GET',base+'/status/'+job_id,headers=headers),
                        check_cancel,time.sleep,'RunPod video status check failed; charges may still apply')
                    state=status.get('status')
                    if state=='COMPLETED':
                        completed=True;result=status.get('output')
                        if not isinstance(result,dict):raise RunpodVideoError('invalid_result')
                        cost=result.get('cost')
                        if isinstance(cost,bool) or not isinstance(cost,(int,float)) or not math.isfinite(cost) or not 0<=cost<=1_000_000:cost=None
                        # Signed asset URLs are never passed to persistence or logs.
                        on_response({'cost':cost})
                        url=result.get('result')
                        if not safe_video_url(url):raise RunpodVideoError('unsupported_location')
                        try:
                            with client.stream('GET',url,headers={'Accept-Encoding':'identity'}) as download:
                                download.raise_for_status();require_identity_encoding(download,'RunPod video')
                                chunks=[];size=0
                                for chunk in download.iter_bytes():
                                    check_cancel();size+=len(chunk)
                                    if size>MAX_VIDEO_BYTES:raise RunpodVideoError('invalid_media')
                                    chunks.append(chunk)
                        except httpx.HTTPError as exc:
                            raise RunpodVideoError('download_failed') from exc
                        data=b''.join(chunks)
                        if len(data)<12 or data[4:8]!=b'ftyp':raise RunpodVideoError('invalid_media')
                        # Never overwrite an existing file or follow an output symlink.
                        created=False
                        try:
                            with output.open('xb') as destination:
                                created=True;destination.write(data)
                            try: probe_video(output,duration,upper_tolerance=0.15)
                            except RuntimeError as exc: raise RunpodVideoError('video_validation') from exc
                            check_cancel()
                        except BaseException:
                            if created:output.unlink(missing_ok=True)
                            raise
                        return
                    if state in ('FAILED','CANCELLED','TIMED_OUT'):
                        completed=True;raise RuntimeError(f'RunPod video job ended with status {state}')
                    if state not in ('IN_QUEUE','IN_PROGRESS'):raise RuntimeError('RunPod returned an unrecognized video status')
                    time.sleep(1)
                raise TimeoutError('RunPod video job timed out; charges may still apply')
            except InterruptedError:
                if job_id and not completed:
                    try:RunpodImageProvider._json(client,'POST',base+'/cancel/'+job_id,headers=headers)
                    except (httpx.HTTPError,RuntimeError):pass
                raise
