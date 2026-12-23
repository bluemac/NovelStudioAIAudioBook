"""Local-only opt-in lip-sync service contract; no model is bundled."""
import os
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from ..http_safety import require_identity_encoding
from pydantic import BaseModel, Field, model_validator
from .local_http import MAX_VIDEO_BYTES, probe_video

class LocalLipSyncSettings(BaseModel):
    url: str
    model_revision: str = Field(min_length=1,max_length=100)
    @model_validator(mode='after')
    def local_only(self):
        p=urlsplit(self.url)
        if p.scheme!='http' or p.hostname not in ('localhost','127.0.0.1','host.docker.internal') or p.username or p.password or p.path not in ('','/') or p.query or p.fragment:
            raise ValueError('Lip-sync URL must be a local HTTP origin without credentials or a path')
        try: p.port
        except ValueError as exc: raise ValueError('Invalid lip-sync URL port') from exc
        if not self.model_revision.strip(): raise ValueError('Lip-sync model revision cannot be blank')
        self.url=self.url.rstrip('/');self.model_revision=self.model_revision.strip();return self

def configured_lip_sync(provider_override=None, local_config=None):
    local_config=local_config or {}
    if (provider_override or os.environ.get('LIP_SYNC_PROVIDER','none'))!='local_http': return None
    return LocalLipSyncSettings(url=local_config.get('lip_sync_local_url') or os.environ.get('LIP_SYNC_LOCAL_URL',''),model_revision=local_config.get('lip_sync_model_revision') or os.environ.get('LIP_SYNC_MODEL_REVISION',''))

class LocalLipSyncProvider:
    def __init__(self, settings: LocalLipSyncSettings): self.settings=settings
    def synchronize(self, video: Path, speech: Path, seconds: float, output: Path, check_cancel, request_id: str):
        if len(request_id)!=64 or any(c not in '0123456789abcdef' for c in request_id): raise ValueError('Invalid lip-sync request ID')
        if not 0 < seconds <= 3600: raise ValueError('Invalid lip-sync duration')
        if not 0 < video.stat().st_size <= MAX_VIDEO_BYTES or not 0 < speech.stat().st_size <= 100 * 1024 * 1024: raise ValueError('Lip-sync inputs must be nonempty and within the size limit')
        if output.resolve() in (video.resolve(), speech.resolve()): raise ValueError('Lip-sync output must differ from the input files')
        check_cancel()
        with httpx.Client(timeout=600,trust_env=False,follow_redirects=False) as client:
            with video.open('rb') as v, speech.open('rb') as a:
                with client.stream('POST',self.settings.url+'/synchronize',data={'duration':str(seconds),'request_id':request_id},files={'video':('scene.mp4',v,'video/mp4'),'speech':('speech.wav',a,'audio/wav')},headers={'Accept-Encoding':'identity'}) as response:
                    response.raise_for_status();chunks=[];total=0
                    require_identity_encoding(response, 'Local lip-sync service')
                    for chunk in response.iter_bytes():
                        check_cancel();total+=len(chunk)
                        if total>MAX_VIDEO_BYTES: raise RuntimeError('Lip-sync response exceeds 100 MB')
                        chunks.append(chunk)
        data=b''.join(chunks)
        if len(data)<12 or data[4:8]!=b'ftyp': raise RuntimeError('Lip-sync service must return MP4')
        output.write_bytes(data)
        try: probe_video(output,seconds);check_cancel()
        except BaseException: output.unlink(missing_ok=True);raise
