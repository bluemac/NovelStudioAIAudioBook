"""Voice provider contracts; the optional HTTP service is not bundled."""
import io
import hashlib
import json
import os
import shutil
import subprocess
import time
import wave
from pathlib import Path
from typing import Callable, Literal, Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, model_validator
from . import media
from .http_safety import require_identity_encoding

EMOTIONS = {'anger', 'fear', 'sadness', 'excitement', 'confidence', 'whispering', 'shouting', 'suspense', 'exhaustion'}
MAX_BYTES = 25 * 1024 * 1024

class VoiceSettings(BaseModel):
    provider: Literal['system', 'local_http', 'piper', 'elevenlabs', 'runpod_voice', 'openai_realtime'] = 'system'
    url: str = ''
    model_revision: str = Field(default='', max_length=100)
    emotions: list[str] = Field(default_factory=list)
    piper_executable: str = ''
    piper_executable_hash: str = ''
    piper_engine_revision: str = Field(default='', max_length=100)
    piper_models: dict[str, dict[str, str]] = Field(default_factory=dict)
    elevenlabs_model: str = ''
    elevenlabs_voice_map: dict[str, str] = Field(default_factory=dict)
    elevenlabs_micros_per_1000_characters: int = 0
    runpod_voice_map: dict[str, str] = Field(default_factory=dict)
    runpod_micros_per_1000_characters: int = 0
    openai_realtime_voice_map: dict[str, str] = Field(default_factory=dict)
    openai_realtime_max_cost_micros: int = 0

    @model_validator(mode='after')
    def validate_settings(self):
        if self.provider == 'local_http':
            parts = urlsplit(self.url)
            if parts.scheme != 'http' or parts.hostname not in ('localhost', '127.0.0.1', 'host.docker.internal') or parts.username or parts.password or parts.path not in ('', '/') or parts.query or parts.fragment:
                raise ValueError('Voice URL must be a local HTTP origin without credentials or a path')
            try: parts.port
            except ValueError as exc: raise ValueError('Invalid voice URL port') from exc
            if not self.model_revision.strip(): raise ValueError('Set VOICE_LOCAL_MODEL_REVISION')
            self.url = self.url.rstrip('/')
            self.model_revision = self.model_revision.strip()
            if not set(self.emotions).issubset(EMOTIONS): raise ValueError('Unsupported local voice emotion declaration')
            self.emotions = sorted(set(self.emotions))
        if self.provider == 'piper':
            if not self.piper_executable or not self.piper_executable_hash or set(self.piper_models) != set(media.VOICES):
                raise ValueError('Piper requires an executable and a model for every application voice')
            if any(set(model) != {'path', 'hash', 'config_hash'} for model in self.piper_models.values()):
                raise ValueError('Invalid Piper model snapshot')
        if self.provider == 'elevenlabs':
            from .elevenlabs_voice import ElevenLabsSettings
            ElevenLabsSettings(model=self.elevenlabs_model, voice_map=self.elevenlabs_voice_map,
                               micros_per_1000_characters=self.elevenlabs_micros_per_1000_characters)
        if self.provider == 'runpod_voice':
            from .runpod_voice import RunpodVoiceSettings
            RunpodVoiceSettings(voice_map=self.runpod_voice_map,micros_per_1000_characters=self.runpod_micros_per_1000_characters)
        if self.provider == 'openai_realtime':
            from .openai_realtime_speech import OpenAIRealtimeSettings
            OpenAIRealtimeSettings(voice_map=self.openai_realtime_voice_map,max_cost_micros=self.openai_realtime_max_cost_micros)
        return self

    def cache_dump(self):
        """Keep pre-existing local voice cache identities stable."""
        excluded = set() if self.provider == 'elevenlabs' else {
            'elevenlabs_model', 'elevenlabs_voice_map', 'elevenlabs_micros_per_1000_characters'}
        if self.provider != 'runpod_voice': excluded.update({'runpod_voice_map','runpod_micros_per_1000_characters'})
        if self.provider != 'openai_realtime': excluded.update({'openai_realtime_voice_map','openai_realtime_max_cost_micros'})
        return self.model_dump(mode='json', exclude=excluded)

    def cache_json(self):
        excluded = set() if self.provider == 'elevenlabs' else {
            'elevenlabs_model', 'elevenlabs_voice_map', 'elevenlabs_micros_per_1000_characters'}
        if self.provider != 'runpod_voice': excluded.update({'runpod_voice_map','runpod_micros_per_1000_characters'})
        if self.provider != 'openai_realtime': excluded.update({'openai_realtime_voice_map','openai_realtime_max_cost_micros'})
        return self.model_dump_json(exclude=excluded)


def effective_piper_revision(local_config=None):
    local_config = local_config or {}
    return (local_config.get('piper_engine_revision') or os.environ.get('PIPER_ENGINE_REVISION', '')).strip()

def file_hash(path: Path, check_cancel: Callable[[], None] | None = None) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            if check_cancel: check_cancel()
            digest.update(chunk)
    if check_cancel: check_cancel()
    return digest.hexdigest()

def configured_voice_settings(provider_override: str | None = None, local_config: dict | None = None) -> VoiceSettings:
    local_config = local_config or {}
    provider = (provider_override or os.environ.get('VOICE_PROVIDER', 'system')).lower()
    if provider == 'openai_realtime':
        from .openai_realtime_speech import configured_openai_realtime
        settings=configured_openai_realtime()
        return VoiceSettings(provider='openai_realtime',openai_realtime_voice_map=settings.voice_map,
            openai_realtime_max_cost_micros=settings.max_cost_micros)
    if provider == 'runpod_voice':
        from .runpod_voice import configured_runpod_voice
        settings=configured_runpod_voice()
        return VoiceSettings(provider='runpod_voice',runpod_voice_map=settings.voice_map,
            runpod_micros_per_1000_characters=settings.micros_per_1000_characters)
    if provider == 'elevenlabs':
        from .elevenlabs_voice import configured_elevenlabs_settings
        settings = configured_elevenlabs_settings()
        return VoiceSettings(provider='elevenlabs', elevenlabs_model=settings.model,
            elevenlabs_voice_map=settings.voice_map,
            elevenlabs_micros_per_1000_characters=settings.micros_per_1000_characters)
    if provider == 'piper':
        executable = shutil.which(os.environ.get('PIPER_EXECUTABLE', 'piper'))
        if not executable:
            raise ValueError('Piper executable not found; install Piper in both API and worker environments')
        try:
            root = Path(os.environ.get('PIPER_MODEL_DIR', '/models/piper')).resolve(strict=True)
            if not root.is_dir():
                raise ValueError('Piper model directory must be a directory')
        except OSError as exc:
            raise ValueError('Piper model directory is unavailable') from exc
        try:
            mapping = local_config.get('piper_voice_map') or json.loads(os.environ.get('PIPER_VOICE_MAP', '{}'))
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError('PIPER_VOICE_MAP must be a JSON object') from exc
        if not isinstance(mapping, dict) or set(mapping) != set(media.VOICES):
            raise ValueError('PIPER_VOICE_MAP must map every application voice ID to a model filename')
        try:
            models = {}
            hashes = {}
            for voice, name in sorted(mapping.items()):
                if not isinstance(name, str): raise ValueError('Piper model filenames must be strings')
                model = (root / name).resolve(strict=True)
                if not model.is_relative_to(root) or model.suffix != '.onnx' or not model.is_file():
                    raise ValueError('Piper models must be ONNX files inside PIPER_MODEL_DIR')
                config = Path(str(model) + '.json').resolve(strict=True)
                if not config.is_relative_to(root) or not config.is_file(): raise ValueError('Piper model config must be inside PIPER_MODEL_DIR')
                for path in (model, config):
                    if path not in hashes: hashes[path] = file_hash(path)
                models[voice] = {'path': str(model), 'hash': hashes[model], 'config_hash': hashes[config]}
            executable = str(Path(executable).resolve(strict=True))
            return VoiceSettings(provider='piper', piper_executable=executable, piper_executable_hash=file_hash(Path(executable)), piper_engine_revision=effective_piper_revision(local_config), piper_models=models)
        except OSError as exc:
            raise ValueError('A Piper model, model configuration, or executable is missing or unreadable') from exc
    return VoiceSettings(provider=provider, url=local_config.get('voice_local_url') or os.environ.get('VOICE_LOCAL_URL', ''), model_revision=local_config.get('voice_local_model_revision') or os.environ.get('VOICE_LOCAL_MODEL_REVISION', ''), emotions=[x.strip().lower() for x in os.environ.get('VOICE_LOCAL_EMOTIONS', '').split(',') if x.strip()])

class VoiceProvider(Protocol):
    def synthesize(self, text: str, voice: str, output: Path, emotion: str, speed: float, check_cancel: Callable[[], None]) -> None: ...

class SystemVoiceProvider:
    def synthesize(self, text, voice, output, emotion, speed, check_cancel):
        check_cancel()
        media.speech(text, voice, output, emotion, speed, check_cancel)
        check_cancel()

class LocalHTTPVoiceProvider:
    def __init__(self, settings: VoiceSettings): self.settings = settings
    def synthesize(self, text, voice, output, emotion, speed, check_cancel):
        check_cancel()
        payload = {'text': text, 'voice_id': voice, 'speed': speed}
        if emotion.lower() in self.settings.emotions: payload['emotion'] = emotion.lower()
        with httpx.Client(timeout=180, trust_env=False, follow_redirects=False) as client:
            with client.stream('POST', self.settings.url + '/synthesize', json=payload, headers={'Accept-Encoding':'identity'}) as response:
                response.raise_for_status()
                require_identity_encoding(response, 'Local voice service')
                chunks = []; size = 0
                for chunk in response.iter_bytes():
                    check_cancel(); size += len(chunk)
                    if size > MAX_BYTES: raise RuntimeError('Local voice service returned more than 25 MB')
                    chunks.append(chunk)
        data = b''.join(chunks)
        validate_wav(data)
        check_cancel()
        output.write_bytes(data)

def validate_wav(data: bytes) -> None:
    try:
        with wave.open(io.BytesIO(data), 'rb') as wav:
            frames, rate = wav.getnframes(), wav.getframerate()
            channels, width = wav.getnchannels(), wav.getsampwidth()
            if wav.getcomptype() != 'NONE' or channels not in (1, 2) or width not in (1, 2, 3, 4) or not 8000 <= rate <= 192000 or not 0 < frames <= rate * 600:
                raise ValueError('Unsupported WAV properties')
            if len(wav.readframes(frames)) != frames * channels * width: raise ValueError('Truncated WAV')
    except (wave.Error, EOFError, ValueError) as exc:
        raise RuntimeError('Voice provider must return valid uncompressed mono or stereo WAV audio') from exc

class PiperVoiceProvider:
    """Run a locally installed Piper CLI without passing text through a shell."""
    def __init__(self, settings: VoiceSettings, current_revision=None):
        self.settings = settings
        self.current_revision = current_revision or effective_piper_revision
    def synthesize(self, text, voice, output, emotion, speed, check_cancel):
        check_cancel()
        model = self.settings.piper_models.get(voice)
        if not model: raise RuntimeError('No Piper model is assigned to this voice')
        path = Path(model['path'])
        if self.settings.piper_engine_revision != self.current_revision():
            raise RuntimeError('Piper engine revision changed since this job was queued')
        try:
            if (file_hash(Path(self.settings.piper_executable), check_cancel) != self.settings.piper_executable_hash or
                file_hash(path, check_cancel) != model['hash'] or file_hash(Path(str(path) + '.json'), check_cancel) != model['config_hash']):
                raise RuntimeError('Piper executable or model changed since this job was queued')
        except InterruptedError:
            raise
        except OSError as exc:
            raise RuntimeError('Piper executable or model is unavailable') from exc
        if not 0.5 <= speed <= 2: raise ValueError('Piper speech speed must be between 0.5 and 2')
        command = [self.settings.piper_executable, '--model', str(path), '--config', str(path) + '.json', '--output_file', str(output), '--length_scale', str(1 / speed)]
        try:
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                start = time.monotonic()
                payload = text.encode('utf-8')
                while True:
                    try:
                        process.communicate(input=payload, timeout=1)
                        break
                    except subprocess.TimeoutExpired:
                        payload = None
                        check_cancel()
                        if time.monotonic() - start > 600: raise RuntimeError('Piper timed out')
                if process.returncode: raise RuntimeError('Piper failed to synthesize speech')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
            with output.open('rb') as source: data = source.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES: raise RuntimeError('Piper returned more than 25 MB')
            validate_wav(data)
            check_cancel()
        except BaseException:
            output.unlink(missing_ok=True)
            raise

def voice_provider(settings: VoiceSettings, current_piper_revision=None, authorize_paid=None) -> VoiceProvider:
    if settings.provider == 'openai_realtime':
        from .openai_realtime_speech import OpenAIRealtimeVoiceProvider
        return OpenAIRealtimeVoiceProvider(settings.openai_realtime_voice_map,authorize_paid)
    if settings.provider == 'runpod_voice': raise RuntimeError('RunPod voice requires a durable submission attempt')
    if settings.provider == 'elevenlabs':
        from .elevenlabs_voice import ElevenLabsVoiceProvider
        return ElevenLabsVoiceProvider(settings.elevenlabs_model, settings.elevenlabs_voice_map, authorize_paid)
    if settings.provider == 'local_http': return LocalHTTPVoiceProvider(settings)
    if settings.provider == 'piper': return PiperVoiceProvider(settings, current_piper_revision)
    return SystemVoiceProvider()
