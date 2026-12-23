"""ElevenLabs speech transport for explicitly approved episode jobs.

The caller must reserve a paid attempt and provide its authorization callback.
This module does not implement voice cloning or create new voices.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import re
from typing import Callable
import wave

import httpx
from pydantic import BaseModel, Field, model_validator

from .http_safety import require_identity_encoding
from . import media
from .voice import MAX_BYTES, validate_wav
from ..services.costing.budget import paid_generation_enabled, dollars_to_micros, configured_monthly_limit

IDENTIFIER = re.compile(r'[A-Za-z0-9_-]{1,128}\Z')
MAX_TEXT = 5000
SAMPLE_RATE = 24000
DIRECT_PREFIX = 'elevenlabs:'

def resolve_voice_id(voice: str, voice_map: dict[str,str]) -> str | None:
    """Resolve an existing licensed provider voice or a configured shared slot."""
    mapped=voice_map.get(voice)
    if mapped: return mapped
    if isinstance(voice,str) and voice.startswith(DIRECT_PREFIX):
        direct=voice[len(DIRECT_PREFIX):]
        if len(direct)<=88 and IDENTIFIER.fullmatch(direct): return direct
    return None


class ElevenLabsSettings(BaseModel):
    """Non-secret values suitable for an immutable job snapshot."""
    model: str = Field(min_length=1, max_length=128)
    voice_map: dict[str, str]
    micros_per_1000_characters: int = Field(gt=0, le=1_000_000_000_000)

    @model_validator(mode='after')
    def valid_settings(self):
        if not IDENTIFIER.fullmatch(self.model) or set(self.voice_map) != set(media.VOICES):
            raise ValueError('Configure the ElevenLabs model and all application voice mappings')
        if any(not IDENTIFIER.fullmatch(value) for value in self.voice_map.values()):
            raise ValueError('Configure valid ElevenLabs voice IDs')
        return self

    def estimate_segment_micros(self, text: str) -> int:
        if not text.strip() or len(text) > MAX_TEXT:
            raise ValueError('ElevenLabs speech segments must contain 1 to 5000 characters')
        # Count UTF-16 code units conservatively for non-BMP characters; actual
        # provider billing may use different rules and remains unconfirmed.
        units = len(text.encode('utf-16-le', 'surrogatepass')) // 2
        amount = (units * self.micros_per_1000_characters + 999) // 1000
        if amount > 1_000_000_000_000: raise ValueError('Speech estimate is too large')
        return amount


def configured_elevenlabs_settings() -> ElevenLabsSettings:
    """Read backend-only configuration without making a provider request."""
    configured_monthly_limit()
    try:
        voice_map = json.loads(os.environ.get('ELEVENLABS_VOICE_MAP', '{}'))
    except (TypeError, ValueError) as exc:
        raise ValueError('ELEVENLABS_VOICE_MAP must be a JSON object') from exc
    return ElevenLabsSettings(model=os.environ.get('ELEVENLABS_MODEL', ''), voice_map=voice_map,
        micros_per_1000_characters=dollars_to_micros(os.environ.get('ELEVENLABS_COST_PER_1000_CHARACTERS_USD', '0')))


class ElevenLabsVoiceProvider:
    """Synthesize using a pre-existing licensed voice and bounded PCM response."""
    def __init__(self, model: str, voice_map: dict[str, str], authorize: Callable[[], bool] | None = None):
        if not isinstance(model, str) or not IDENTIFIER.fullmatch(model):
            raise ValueError('Set a valid ElevenLabs model identifier')
        if not isinstance(voice_map, dict) or not voice_map or any(not isinstance(key, str) or not isinstance(value, str) or not IDENTIFIER.fullmatch(value)
                                for key, value in voice_map.items()):
            raise ValueError('Configure licensed ElevenLabs voice IDs')
        self.model, self.voice_map, self.authorize = model, dict(voice_map), authorize

    def synthesize(self, text: str, voice: str, output: Path, emotion: str, speed: float, check_cancel: Callable[[], None]) -> None:
        if not paid_generation_enabled():
            raise RuntimeError('Paid speech generation is disabled')
        if self.authorize is None:
            raise RuntimeError('Paid speech requires a reserved and approved attempt')
        voice_id = resolve_voice_id(voice, self.voice_map)
        if not voice_id: raise ValueError('No licensed ElevenLabs voice is assigned')
        if not text.strip() or len(text) > MAX_TEXT:
            raise ValueError('ElevenLabs speech segments must contain 1 to 5000 characters')
        if not 0.7 <= speed <= 1.2:
            raise ValueError('ElevenLabs speech speed must be between 0.7 and 1.2')
        credential = os.environ.get('ELEVENLABS_API_KEY', '')
        if not credential: raise RuntimeError('ELEVENLABS_API_KEY is not configured on the worker')
        # Emotion is not inserted into the text. The selected model/voice may
        # provide its own delivery; no unsupported per-emotion control is claimed.
        payload = {'text':text, 'model_id':self.model, 'voice_settings':{'speed':speed}}
        check_cancel()
        if self.authorize() is not True:
            raise RuntimeError('Paid speech attempt was not authorized')
        # Never retry a POST automatically: a failed or lost response can be billed.
        with httpx.Client(timeout=180, trust_env=False, follow_redirects=False) as client:
            with client.stream('POST', f'https://api.elevenlabs.io/v1/text-to-speech/{voice_id}',
                params={'output_format':'pcm_24000'}, headers={'xi-api-key':credential,'Accept-Encoding':'identity'}, json=payload) as response:
                response.raise_for_status()
                require_identity_encoding(response, 'ElevenLabs')
                content_type = response.headers.get('content-type', '').split(';',1)[0].strip().lower()
                if content_type not in ('audio/pcm','application/octet-stream'):
                    raise RuntimeError('ElevenLabs returned an unexpected audio format')
                chunks=[]; size=0
                for chunk in response.iter_bytes():
                    check_cancel(); size+=len(chunk)
                    if size>MAX_BYTES: raise RuntimeError('ElevenLabs audio exceeds 25 MB')
                    chunks.append(chunk)
        data=b''.join(chunks)
        if not data or len(data)%2: raise RuntimeError('ElevenLabs returned invalid PCM audio')
        buffer=io.BytesIO()
        with wave.open(buffer,'wb') as wav:
            wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(SAMPLE_RATE);wav.writeframes(data)
        result=buffer.getvalue();validate_wav(result);check_cancel();output.write_bytes(result)
