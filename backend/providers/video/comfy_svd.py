"""Fixed ComfyUI Stable Video Diffusion image-to-video workflow.

This is an image-conditioned workflow, not a text-conditioned one. It requires
an installed SVD checkpoint and ComfyUI's standard nodes. Not live-verified.
"""
import hashlib
import io
import json
import math
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from ..http_safety import require_identity_encoding, bounded_json_request
from PIL import Image, ImageSequence, UnidentifiedImageError
from pydantic import BaseModel, Field, model_validator
from ..image import read_history
from .local_http import validate_image, probe_video

MAX_BYTES=100*1024*1024

def safe_view_params(image: dict) -> dict[str, str]:
    """Accept only output metadata that stays within ComfyUI's output area."""
    filename = image.get('filename')
    subfolder = image.get('subfolder', '')
    kind = image.get('type', 'output')
    if (not isinstance(filename, str) or not filename or filename in ('.', '..') or
        any(char in filename for char in '/\\:') or any(ord(char) < 32 for char in filename) or
        not isinstance(subfolder, str) or any(char in subfolder for char in '\\:') or
        any(ord(char) < 32 for char in subfolder) or
        (subfolder != '' and any(part in ('', '.', '..') for part in subfolder.split('/'))) or
        kind != 'output'):
        raise RuntimeError('Invalid ComfyUI SVD output location')
    return {'filename': filename, 'subfolder': subfolder, 'type': kind}

class ComfySVDSettings(BaseModel):
    provider: str = Field(default='comfyui_svd', pattern='^comfyui_svd$')
    url: str
    model_revision: str = Field(min_length=1,max_length=100)
    checkpoint: str = Field(min_length=1,max_length=200)
    @model_validator(mode='after')
    def validate(self):
        p=urlsplit(self.url)
        if p.scheme!='http' or p.hostname not in ('localhost','127.0.0.1','host.docker.internal') or p.username or p.password or p.path not in ('','/') or p.query or p.fragment:
            raise ValueError('ComfyUI video URL must be a local HTTP origin')
        try: p.port
        except ValueError as exc: raise ValueError('Invalid ComfyUI port') from exc
        if not self.model_revision.strip() or not self.checkpoint.strip(): raise ValueError('Set video checkpoint and model revision')
        self.url=self.url.rstrip('/');self.model_revision=self.model_revision.strip();self.checkpoint=self.checkpoint.strip();return self

def configured_comfy_svd(local_config=None):
    local_config=local_config or {}
    return ComfySVDSettings(url=local_config.get('video_local_url') or os.environ.get('VIDEO_LOCAL_URL',''),model_revision=local_config.get('video_local_model_revision') or os.environ.get('VIDEO_LOCAL_MODEL_REVISION',''),checkpoint=local_config.get('video_comfy_checkpoint') or os.environ.get('VIDEO_COMFY_CHECKPOINT',''))

class ComfySVDProvider:
    def __init__(self, settings: ComfySVDSettings, timeout: float=600): self.settings,self.timeout=settings,timeout
    def workflow(self, image_name: str, seed: int, frames: int):
        return {
            '1':{'class_type':'ImageOnlyCheckpointLoader','inputs':{'ckpt_name':self.settings.checkpoint}},
            '2':{'class_type':'LoadImage','inputs':{'image':image_name}},
            '3':{'class_type':'SVD_img2vid_Conditioning','inputs':{'clip_vision':['1',1],'init_image':['2',0],'vae':['1',2],'width':1024,'height':576,'video_frames':frames,'motion_bucket_id':127,'fps':6,'augmentation_level':0.0}},
            '4':{'class_type':'VideoLinearCFGGuidance','inputs':{'model':['1',0],'min_cfg':1.0}},
            '5':{'class_type':'KSampler','inputs':{'model':['4',0],'seed':seed,'steps':20,'cfg':2.5,'sampler_name':'euler','scheduler':'karras','positive':['3',0],'negative':['3',1],'latent_image':['3',2],'denoise':1.0}},
            '6':{'class_type':'VAEDecode','inputs':{'samples':['5',0],'vae':['1',2]}},
            '7':{'class_type':'SaveAnimatedWEBP','inputs':{'images':['6',0],'filename_prefix':'novelstudio-video','fps':6,'lossless':False,'quality':85,'method':'default'}},
        }
    def generate(self, image: Path, prompt: str, seconds: float, output: Path, check_cancel, request_id: str):
        if output.resolve() == image.resolve(): raise ValueError('Animation output must differ from the input image')
        data=validate_image(image)
        if not 0 < seconds <= 3600 or len(prompt)>2000 or not re.fullmatch('[0-9a-f]{64}',request_id): raise ValueError('Invalid SVD request')
        # SVD generates at most 25 source frames. Longer scenes loop them locally.
        frames=max(2,min(25,math.ceil(seconds*6)))
        base=self.settings.url; deadline=time.monotonic()+self.timeout
        filename='novelstudio-'+hashlib.sha256(data).hexdigest()+'.png'
        with httpx.Client(timeout=30,trust_env=False,follow_redirects=False) as client:
            check_cancel()
            info=bounded_json_request(client,'POST',base+'/upload/image',check_cancel,files={'image':(filename,data,'image/png')},data={'type':'input','overwrite':'true'})
            if not isinstance(info,dict) or info.get('name')!=filename or info.get('subfolder','') not in ('',None) or info.get('type','input')!='input': raise RuntimeError('Invalid ComfyUI upload response')
            check_cancel()
            response=bounded_json_request(client,'POST',base+'/prompt',check_cancel,json={'prompt':self.workflow(filename,int(request_id[:15],16),frames)})
            prompt_id=response.get('prompt_id','')
            if not isinstance(prompt_id,str) or not re.fullmatch('[A-Za-z0-9_-]{1,128}',prompt_id): raise RuntimeError('Invalid ComfyUI prompt ID')
            while time.monotonic()<deadline:
                check_cancel();history=read_history(client,base+'/history/'+prompt_id,check_cancel); item=history.get(prompt_id)
                if item:
                    if not isinstance(item, dict) or not isinstance(item.get('status', {}), dict) or not isinstance(item.get('outputs', {}), dict):
                        raise RuntimeError('Invalid ComfyUI SVD history response')
                    if item.get('status',{}).get('status_str')=='error': raise RuntimeError('ComfyUI SVD workflow failed')
                    outputs = item.get('outputs', {}).values()
                    if any(not isinstance(result, dict) or not isinstance(result.get('images', []), list) or
                           any(not isinstance(entry, dict) for entry in result.get('images', [])) for result in outputs):
                        raise RuntimeError('Invalid ComfyUI SVD output metadata')
                    images=[entry for result in item.get('outputs',{}).values() for entry in result.get('images',[])]
                    if images:
                        params=safe_view_params(images[0])
                        with client.stream('GET',base+'/view',params=params,headers={'Accept-Encoding':'identity'}) as result:
                            result.raise_for_status();chunks=[];size=0
                            require_identity_encoding(result, 'ComfyUI video service')
                            for chunk in result.iter_bytes():
                                check_cancel();size+=len(chunk)
                                if size>MAX_BYTES: raise RuntimeError('ComfyUI video exceeds 100 MB')
                                chunks.append(chunk)
                        self.convert(b''.join(chunks),output,seconds,check_cancel);return
                    if item.get('status',{}).get('completed'): raise RuntimeError('ComfyUI completed without an animated image')
                time.sleep(1)
        raise TimeoutError('ComfyUI SVD workflow timed out')
    def convert(self, data: bytes, output: Path, seconds: float, check_cancel):
        try:
            with tempfile.TemporaryDirectory(prefix='novelstudio-svd-') as directory:
                folder=Path(directory)
                with Image.open(io.BytesIO(data)) as animated:
                    if animated.format!='WEBP' or animated.width*animated.height>16777216 or not 2<=getattr(animated,'n_frames',0)<=25: raise ValueError('Invalid animated WEBP')
                    count=0
                    for frame in ImageSequence.Iterator(animated):
                        check_cancel();frame.convert('RGB').save(folder/f'{count:04d}.png');count+=1
                # Loop decoded frames to fill the measured scene, without network inputs.
                command=[os.environ.get('FFMPEG','ffmpeg'),'-loglevel','error','-y','-stream_loop','-1','-framerate','6','-protocol_whitelist','file,pipe','-i',str(folder/'%04d.png'),'-r','24','-frames:v',str(max(1,math.floor(seconds*24))),'-an','-c:v','libx264','-pix_fmt','yuv420p',str(output)]
                process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                try:
                    deadline=time.monotonic()+600
                    while True:
                        check_cancel()
                        if time.monotonic()>=deadline: raise TimeoutError('SVD conversion timed out')
                        try:
                            _, stderr=process.communicate(timeout=1)
                            break
                        except subprocess.TimeoutExpired: pass
                    if process.returncode: raise RuntimeError('SVD conversion failed: ' + stderr[-1000:].decode(errors='replace'))
                finally:
                    if process.poll() is None:
                        process.terminate()
                        try: process.communicate(timeout=3)
                        except subprocess.TimeoutExpired: process.kill();process.communicate()
                probe_video(output,seconds);check_cancel()
        except InterruptedError:
            output.unlink(missing_ok=True);raise
        except (UnidentifiedImageError,Image.DecompressionBombError,OSError,ValueError,subprocess.SubprocessError) as exc:
            output.unlink(missing_ok=True);raise RuntimeError('Could not validate or convert ComfyUI SVD output') from exc
        except BaseException:
            # A failed probe or cancellation callback must not leave a partial
            # conversion for a retry to mistake for a valid asset.
            output.unlink(missing_ok=True);raise
