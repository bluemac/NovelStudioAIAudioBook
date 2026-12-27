"""Guarded Runway Kling 3 image-to-video adapter. No audio is requested or accepted."""
import base64
import json
import logging
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from ..http_safety import require_identity_encoding
from ...jobs.retry import safe_read
from ...services.costing.budget import paid_generation_enabled
from .local_http import validate_image,probe_video,MAX_VIDEO_BYTES

TASK_ID=re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',re.I)
logging.getLogger('httpx').setLevel(logging.WARNING)


class RunwayOutputHostError(RuntimeError):
    def __init__(self):
        super().__init__('Runway returned an unsupported video location; verify the provider output host and update RUNWAY_OUTPUT_HOST in the backend configuration.')


def safe_output_url(value,host):
    if not isinstance(value,str) or len(value)>8192:return False
    try:
        parts=urlsplit(value)
        return parts.scheme=='https' and parts.hostname==host and parts.port in (None,443) and not parts.username and not parts.password and not parts.fragment and parts.path.startswith('/') and not parts.path.startswith('//')
    except ValueError:return False


def control(client,method,url,headers,**kwargs):
    with client.stream(method,url,headers={**headers,'Accept-Encoding':'identity'},**kwargs) as response:
        response.raise_for_status();require_identity_encoding(response,'Runway')
        content=bytearray()
        for chunk in response.iter_bytes():
            content.extend(chunk)
            if len(content)>2_000_000:raise RuntimeError('Runway response exceeds the size limit')
    try:
        result=json.loads(content)
        if not isinstance(result,dict):raise ValueError('Expected an object')
        return result
    except (ValueError,TypeError) as exc:raise RuntimeError('Runway returned invalid JSON') from exc


class RunwayKlingProvider:
    def __init__(self,settings,timeout=900):
        if not 1<=timeout<=3600:raise ValueError('Invalid Runway timeout')
        self.settings=settings;self.timeout=timeout
    def generate(self,image:Path,prompt:str,duration:int,output:Path,check_cancel,*,authorize=None,remote_id=None,on_submitted=None,on_response=None):
        if not paid_generation_enabled():raise RuntimeError('Paid video generation is disabled')
        key=os.environ.get('RUNWAYML_API_SECRET','')
        if not key:raise RuntimeError('RUNWAYML_API_SECRET is not configured on the worker')
        if not isinstance(prompt,str) or not 0<len(prompt.strip())<=2000 or duration not in (6,10):raise ValueError('Runway animation requires a prompt and 6 or 10 seconds')
        if output.resolve()==image.resolve() or output.exists() or output.is_symlink():raise ValueError('Animation output is unavailable')
        if remote_id is not None and (not isinstance(remote_id,str) or not TASK_ID.fullmatch(remote_id)):raise ValueError('Invalid Runway task ID')
        # A submitted task may need retrieval after Runway changes its CDN host.
        # Only a known remote ID can use the current backend host override; the
        # approved snapshot still determines submission identity and pricing.
        output_host=self.settings.output_host
        if remote_id is not None and os.environ.get('RUNWAY_OUTPUT_HOST'):
            from ...services.costing.video import RunwayKlingSettings
            output_host=RunwayKlingSettings.model_validate({**self.settings.model_dump(),'output_host':os.environ['RUNWAY_OUTPUT_HOST']}).output_host
        if remote_id is None and (not callable(authorize) or not callable(on_submitted)):raise RuntimeError('A reserved request and durable submission callback are required')
        if not callable(on_response):raise RuntimeError('A durable response callback is required')
        body=None
        if remote_id is None:
            data=validate_image(image);encoded=base64.b64encode(data).decode('ascii')
            if len(encoded)+22>5_000_000:raise ValueError('Runway image data URI must be at most 5 MB')
            body={'model':'kling3.0_pro','promptImage':'data:image/png;base64,'+encoded,'promptText':prompt,'duration':duration,'audio':False}
        check_cancel();base='https://api.dev.runwayml.com/v1';headers={'Authorization':'Bearer '+key,'X-Runway-Version':'2024-11-06'}
        task_id=remote_id;completed=False
        with httpx.Client(timeout=30,trust_env=False,follow_redirects=False) as client:
            try:
                if task_id is None:
                    if authorize() is not True:raise RuntimeError('Paid video request was not authorized')
                    result=control(client,'POST',base+'/image_to_video',headers,json=body)
                    candidate=result.get('id')
                    if not isinstance(candidate,str) or not TASK_ID.fullmatch(candidate):raise RuntimeError('Runway submission outcome is uncertain')
                    task_id=candidate;on_submitted(task_id)
                deadline=time.monotonic()+self.timeout
                while time.monotonic()<deadline:
                    check_cancel()
                    status=safe_read(lambda:control(client,'GET',base+'/tasks/'+task_id,headers),check_cancel,time.sleep,'Runway status check failed; charges may still apply')
                    if status.get('id')!=task_id:raise RuntimeError('Runway returned an unexpected task ID')
                    state=status.get('status')
                    if state=='SUCCEEDED':
                        completed=True;on_response({'cost':None})
                        outputs=status.get('output')
                        if not isinstance(outputs,list) or len(outputs)!=1 or not safe_output_url(outputs[0],output_host):raise RunwayOutputHostError()
                        with client.stream('GET',outputs[0],headers={'Accept-Encoding':'identity'}) as download:
                            download.raise_for_status();require_identity_encoding(download,'Runway video');content=bytearray()
                            for chunk in download.iter_bytes():
                                check_cancel();content.extend(chunk)
                                if len(content)>MAX_VIDEO_BYTES:raise RuntimeError('Runway video exceeds the size limit')
                        if len(content)<12 or content[4:8]!=b'ftyp':raise RuntimeError('Runway returned an invalid MP4')
                        created=False
                        try:
                            with output.open('xb') as dest:created=True;dest.write(content)
                            probe_video(output,duration,require_silent=True);check_cancel()
                        except BaseException:
                            if created:output.unlink(missing_ok=True)
                            raise
                        return
                    if state in ('FAILED','CANCELLED'):completed=True;raise RuntimeError(f'Runway task ended with status {state}')
                    if state not in ('PENDING','THROTTLED','RUNNING'):raise RuntimeError('Runway returned an unrecognized task status')
                    time.sleep(5)
                raise TimeoutError('Runway task timed out; charges may still apply')
            except InterruptedError:
                if task_id and not completed:
                    try:
                        with client.stream('DELETE',base+'/tasks/'+task_id,headers=headers): pass
                    except httpx.HTTPError:pass
                raise
