"""Adapter for an explicitly configured, locally hosted WAV generation service.

This is an integration contract, not a bundled sound model. The service accepts
POST /generate with prompt, duration and seed, and returns PCM WAV bytes.
"""
import hashlib
import io
import json
import os
import tempfile
import wave
from pathlib import Path
from typing import Callable, Protocol
from urllib.parse import urlsplit
import httpx
from pydantic import BaseModel, Field, field_validator
from ...jobs.locks import cross_process_cache_lock
from ..http_safety import require_identity_encoding
from ...database.db import ROOT
from ...services.cache_integrity import ensure_cache_integrity, ensure_missing_cache_may_be_created

MAX_BYTES = 25 * 1024 * 1024
UNCERTAIN_SOUND_MESSAGE = 'A previous local sound submission has an unknown outcome; choose a different seed or create a new job after reviewing the service.'
DAMAGED_SOUND_MESSAGE = 'Cached sound is missing or changed; choose a different seed after reviewing the cache.'

class SoundSubmissionUncertain(RuntimeError):
    """A local submission may have completed without a durable cached result."""

class SoundCacheDamaged(RuntimeError):
    """A previously recorded sound cannot safely be reused."""

class LocalSoundRecipe(BaseModel):
    provider: str = Field(default='local-http-v1', pattern='^local-http-v1$')
    url: str
    model_revision: str = Field(min_length=1, max_length=100)
    prompt: str = Field(min_length=1, max_length=2000)
    duration: float = Field(ge=0.5, le=10, allow_inf_nan=False)
    seed: int = Field(ge=0, le=2147483647)

    @field_validator('url')
    @classmethod
    def local_only(cls, value):
        parts=urlsplit(value)
        if parts.scheme!='http' or parts.hostname not in ('localhost','127.0.0.1','host.docker.internal') or parts.username or parts.password or parts.path not in ('','/') or parts.query or parts.fragment:
            raise ValueError('Local sound URL must be an HTTP localhost or host.docker.internal origin without credentials or path')
        try: parts.port
        except ValueError as exc: raise ValueError('Invalid local sound URL port') from exc
        return value.rstrip('/')

    @field_validator('prompt','model_revision')
    @classmethod
    def nonblank(cls, value):
        value=value.strip()
        if not value: raise ValueError('Sound prompt and model revision cannot be blank')
        return value

class SoundProvider(Protocol):
    def generate(self, recipe: LocalSoundRecipe, check_cancel: Callable[[],None]) -> bytes: ...

class LocalHTTPSoundProvider:
    def generate(self, recipe: LocalSoundRecipe, check_cancel: Callable[[],None]) -> bytes:
        check_cancel()
        with httpx.Client(timeout=180, trust_env=False, follow_redirects=False) as client:
            # Do not automatically retry POST: the service may have accepted it.
            with client.stream('POST', recipe.url+'/generate', json=recipe.model_dump(include={'prompt','duration','seed'}), headers={'Accept-Encoding':'identity'}) as response:
                response.raise_for_status()
                require_identity_encoding(response, 'Local sound service')
                chunks=[]; size=0
                for chunk in response.iter_bytes():
                    check_cancel(); size+=len(chunk)
                    if size>MAX_BYTES: raise RuntimeError('Local sound service returned more than 25 MB')
                    chunks.append(chunk)
        data=b''.join(chunks)
        validate_wav(data, recipe.duration)
        return data

def validate_wav(data: bytes, expected: float) -> None:
    try:
        with wave.open(io.BytesIO(data),'rb') as audio:
            rate=audio.getframerate(); frames=audio.getnframes()
            if audio.getcomptype()!='NONE' or audio.getnchannels() not in (1,2) or audio.getsampwidth() not in (1,2,3,4) or not 8000<=rate<=192000 or frames<=0 or abs(frames/rate-expected)>0.5:
                raise ValueError('Unsupported WAV properties')
            frame_size=audio.getnchannels()*audio.getsampwidth()
            if len(audio.readframes(frames)) != frames*frame_size: raise ValueError('Truncated WAV')
    except (wave.Error, EOFError, ValueError) as exc:
        raise RuntimeError('Local sound service must return an uncompressed mono or stereo WAV of the requested duration') from exc

def configured_recipe(prompt: str, duration: float, seed: int, local_config=None) -> LocalSoundRecipe:
    local_config=local_config or {}
    url=(local_config.get('sound_local_url') or os.environ.get('SOUND_LOCAL_URL','')).strip()
    revision=(local_config.get('sound_local_model_revision') or os.environ.get('SOUND_LOCAL_MODEL_REVISION','')).strip()
    if not url or not revision: raise RuntimeError('Local sound generation is unavailable: set SOUND_LOCAL_URL and SOUND_LOCAL_MODEL_REVISION')
    return LocalSoundRecipe(url=url,model_revision=revision,prompt=prompt,duration=duration,seed=seed)

def generate_cached(novel_id: int, recipe: LocalSoundRecipe, cache_scope: str, check_cancel: Callable[[],None], provider: SoundProvider | None = None) -> str:
    payload={'schema':'sound-local-cache-v1','scope':cache_scope,'recipe':recipe.model_dump()}
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    folder=ROOT/'novels'/str(novel_id)/'sounds'; folder.mkdir(parents=True,exist_ok=True)
    path=folder/f'local-{digest}.wav'
    marker=folder/f'local-{digest}.pending'
    with cross_process_cache_lock(ROOT/'cache'/'sound-locks'/f'{novel_id}-{digest}', check_cancel):
        if path.exists() or path.is_symlink():
            try: ensure_cache_integrity(path, 'sound', check_cancel)
            except ValueError as exc: raise SoundCacheDamaged(DAMAGED_SOUND_MESSAGE) from exc
            with path.open('rb') as stream: data=stream.read(MAX_BYTES+1)
            if len(data)>MAX_BYTES: raise RuntimeError('Cached sound exceeds the 25 MB limit')
            validate_wav(data,recipe.duration)
            marker.unlink(missing_ok=True)
            return str(path.relative_to(ROOT))
        try: ensure_missing_cache_may_be_created(path, 'sound')
        except ValueError as exc: raise SoundCacheDamaged(DAMAGED_SOUND_MESSAGE) from exc
        if marker.exists() or marker.is_symlink():
            raise SoundSubmissionUncertain(UNCERTAIN_SOUND_MESSAGE)
        check_cancel()
        with marker.open('x', encoding='utf-8') as stream:
            stream.write('Submission outcome may be unknown; do not automatically resubmit.')
        data=(provider or LocalHTTPSoundProvider()).generate(recipe,check_cancel)
        validate_wav(data,recipe.duration); check_cancel()
        temp=None
        try:
            with tempfile.NamedTemporaryFile(dir=folder,suffix='.tmp',delete=False) as stream:
                temp=Path(stream.name);stream.write(data)
            temp.replace(path)
            ensure_cache_integrity(path, 'sound', check_cancel)
            marker.unlink(missing_ok=True)
        finally:
            if temp: temp.unlink(missing_ok=True)
    return str(path.relative_to(ROOT))
