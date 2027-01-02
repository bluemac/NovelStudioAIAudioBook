"""Optional localhost-only animation service contract; no service is bundled.

The service accepts POST /animate (multipart image, prompt, duration, request_id)
and returns an MP4. Requests are not automatically resubmitted after uncertainty.
"""
import hashlib
import io
import os
import subprocess
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from ..http_safety import require_identity_encoding
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field, model_validator

MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_VIDEO_BYTES = 100 * 1024 * 1024

class LocalVideoSettings(BaseModel):
    provider: str = Field(default='local_http', pattern='^local_http$')
    url: str
    model_revision: str = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def local_only(self):
        parts = urlsplit(self.url)
        if parts.scheme != 'http' or parts.hostname not in ('localhost', '127.0.0.1', 'host.docker.internal') or parts.username or parts.password or parts.path not in ('', '/') or parts.query or parts.fragment:
            raise ValueError('Video URL must be a local HTTP origin without credentials or path')
        try: parts.port
        except ValueError as exc: raise ValueError('Invalid video URL port') from exc
        if not self.model_revision.strip(): raise ValueError('Video model revision cannot be blank')
        self.model_revision = self.model_revision.strip(); self.url = self.url.rstrip('/')
        return self

def configured_local_video(provider_override=None, local_config=None):
    local_config=local_config or {}
    provider = provider_override or os.environ.get('VIDEO_PROVIDER', 'none')
    if provider == 'runway_kling':
        from ...services.costing.video import configured_runway_kling
        return configured_runway_kling()
    if provider == 'runpod_hailuo':
        from ...services.costing.video import configured_hailuo_video
        return configured_hailuo_video(local_config)
    if provider == 'comfyui_svd':
        from .comfy_svd import configured_comfy_svd
        return configured_comfy_svd(local_config)
    if provider != 'local_http': return None
    return LocalVideoSettings(url=local_config.get('video_local_url') or os.environ.get('VIDEO_LOCAL_URL',''), model_revision=local_config.get('video_local_model_revision') or os.environ.get('VIDEO_LOCAL_MODEL_REVISION',''))

def validate_image(path: Path) -> bytes:
    # Read at most the limit even if the file is replaced or grows concurrently.
    with path.open('rb') as source:
        data = source.read(MAX_IMAGE_BYTES + 1)
    if not data or len(data) > MAX_IMAGE_BYTES: raise ValueError('Video source image is empty or too large')
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.format != 'PNG' or img.width * img.height > 16777216: raise ValueError('Unsupported image')
            img.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc: raise ValueError('Video source must be a valid PNG') from exc
    return data

def probe_video(path: Path, expected: float, require_silent: bool = False, upper_tolerance: float = 0.001):
    import json, math
    try:
        result = subprocess.run([os.environ.get('FFPROBE','ffprobe'), '-v','error','-protocol_whitelist','file,pipe', '-show_entries','format=duration:stream=codec_type,width,height', '-of','json',str(path)],capture_output=True,text=True,check=True,timeout=30)
        payload=json.loads(result.stdout); seconds=float(payload['format']['duration'])
        streams = payload['streams']
        if not isinstance(streams, list) or not all(isinstance(stream, dict) for stream in streams):
            raise ValueError('Invalid video streams')
        if require_silent and any(stream.get('codec_type')=='audio' for stream in streams):
            raise ValueError('Generated animation must not contain an audio track')
        videos=[stream for stream in streams if stream.get('codec_type')=='video']
        if not math.isfinite(seconds) or (seconds > expected + upper_tolerance or seconds < expected - 0.15) or len(videos)!=1 or not 0 < videos[0].get('width',0) <= 4096 or not 0 < videos[0].get('height',0) <= 4096:
            raise ValueError('Video dimensions or duration do not match')
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as exc:
        raise RuntimeError('Video service returned an invalid or incorrectly timed video') from exc

class LocalHTTPVideoProvider:
    def __init__(self, settings: LocalVideoSettings): self.settings=settings
    def generate(self, image: Path, prompt: str, seconds: float, output: Path, check_cancel, request_id: str):
        if output.resolve() == image.resolve(): raise ValueError('Animation output must differ from the input image')
        data=validate_image(image)
        if not 0 < seconds <= 3600 or len(prompt)>2000: raise ValueError('Invalid animation prompt or duration')
        if len(request_id)!=64 or any(c not in '0123456789abcdef' for c in request_id): raise ValueError('Invalid video request ID')
        check_cancel()
        with httpx.Client(timeout=600, trust_env=False, follow_redirects=False) as client:
            with client.stream('POST', self.settings.url+'/animate', data={'prompt':prompt,'duration':str(seconds),'request_id':request_id}, files={'image':('source.png',data,'image/png')}, headers={'Accept-Encoding':'identity'}) as response:
                response.raise_for_status(); chunks=[]; total=0
                require_identity_encoding(response, 'Local animation service')
                for chunk in response.iter_bytes():
                    check_cancel(); total+=len(chunk)
                    if total>MAX_VIDEO_BYTES: raise RuntimeError('Local animation response exceeds 100 MB')
                    chunks.append(chunk)
        data=b''.join(chunks)
        if len(data)<12 or data[4:8]!=b'ftyp': raise RuntimeError('Local animation service must return MP4')
        output.write_bytes(data)
        try: probe_video(output,seconds); check_cancel()
        except BaseException: output.unlink(missing_ok=True); raise
