"""ElevenLabs sound-effects transport; callers must reserve paid requests.

The API returns audio, not a confirmed monetary charge. Runtime integration must
record a durable intent before calling this adapter and never automatically
resubmit an uncertain request.
"""
from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Callable
import wave

import httpx

from ..http_safety import require_identity_encoding
from ..voice import MAX_BYTES, validate_wav
from ...services.costing.budget import paid_generation_enabled


class ElevenLabsSoundProvider:
    """Generate a non-musical sound effect using the documented v3 endpoint."""

    def generate(self, prompt: str, duration: float, output: Path,
                 authorize: Callable[[], bool], check_cancel: Callable[[], None]) -> None:
        if not paid_generation_enabled():
            raise RuntimeError('Paid sound generation is disabled')
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 2000:
            raise ValueError('Sound prompt must contain 1 to 2000 characters')
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 0.5 <= duration <= 30:
            raise ValueError('Sound duration must be between 0.5 and 30 seconds')
        if output.exists() or output.is_symlink():
            raise RuntimeError('Sound output already exists')
        credential = os.environ.get('ELEVENLABS_API_KEY', '')
        if not credential:
            raise RuntimeError('ELEVENLABS_API_KEY is not configured on the backend')
        check_cancel()
        if authorize() is not True:
            raise RuntimeError('Paid sound generation requires an approved reservation')
        # POST is intentionally never retried: a lost response may be billable.
        with httpx.Client(timeout=180, trust_env=False, follow_redirects=False) as client:
            with client.stream('POST', 'https://api.elevenlabs.io/v1/sound-generation',
                params={'output_format':'pcm_24000'},
                headers={'xi-api-key':credential, 'Accept-Encoding':'identity'},
                json={'text':prompt, 'duration_seconds':duration, 'model_id':'eleven_text_to_sound_v3',
                      'loop':False}) as response:
                response.raise_for_status()
                require_identity_encoding(response, 'ElevenLabs sound')
                content_type=response.headers.get('content-type', '').split(';',1)[0].strip().lower()
                if content_type not in ('audio/pcm','application/octet-stream'):
                    raise RuntimeError('ElevenLabs returned an unexpected sound format')
                chunks=[]; size=0
                for chunk in response.iter_bytes():
                    check_cancel(); size+=len(chunk)
                    if size>MAX_BYTES: raise RuntimeError('ElevenLabs sound exceeds the size limit')
                    chunks.append(chunk)
        data=b''.join(chunks)
        if not data or len(data)%2: raise RuntimeError('ElevenLabs returned invalid PCM sound')
        buffer=io.BytesIO()
        with wave.open(buffer,'wb') as audio:
            audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(24000); audio.writeframes(data)
        result=buffer.getvalue(); validate_wav(result); check_cancel()
        with output.open('xb') as destination:
            destination.write(result)
