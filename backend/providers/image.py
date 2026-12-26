"""Local image providers. ComfyUI receives a fixed, local-model-only workflow."""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import os
import time
from pathlib import Path
from typing import Callable, Protocol
from urllib.parse import urlsplit

import httpx
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field, model_validator

from . import media
from .http_safety import require_identity_encoding, bounded_json_request
from ..services.costing.budget import dollars_to_micros, configured_monthly_limit, paid_generation_enabled
from ..jobs.retry import safe_read

MAX_IMAGE_BYTES = 25 * 1024 * 1024

class ImageSettings(BaseModel):
    provider: str = 'mock'
    url: str = ''
    checkpoint: str = ''
    model_revision: str = ''
    width: int = Field(default=1024, ge=256, le=2048, multiple_of=64)
    height: int = Field(default=576, ge=256, le=2048, multiple_of=64)
    steps: int = Field(default=20, ge=1, le=100)
    runpod_endpoint_id: str = ''
    openai_model: str = ''
    openai_quality: str = 'low'
    price_micros: int = Field(default=0, ge=0, le=1000000000000)
    seed_variant: int = Field(default=0, ge=0)

    @model_validator(mode='after')
    def validate_provider(self):
        if self.provider not in ('mock', 'comfyui', 'openai', 'runpod'):
            raise ValueError('IMAGE_PROVIDER must be mock, comfyui, openai, or runpod')
        if self.provider == 'openai' and (not self.openai_model or self.openai_quality not in ('low', 'medium', 'high') or self.price_micros <= 0):
            raise ValueError('Set an OpenAI image model, quality, and positive per-request maximum estimate')
        if self.provider == 'runpod':
            import re
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', self.runpod_endpoint_id) or not self.checkpoint.strip() or self.price_micros <= 0:
                raise ValueError('Set a valid Runpod endpoint, checkpoint and positive per-request maximum estimate')
        if self.provider == 'comfyui':
            url = urlsplit(self.url)
            if (url.scheme != 'http' or url.hostname not in ('localhost', '127.0.0.1', 'host.docker.internal')
                or url.username or url.password or url.query or url.fragment or url.path not in ('', '/')):
                raise ValueError('COMFYUI_URL must be a local HTTP server without credentials or a path')
            try: url.port
            except ValueError as exc: raise ValueError('COMFYUI_URL has an invalid port') from exc
            if not self.checkpoint.strip():
                raise ValueError('Set COMFYUI_CHECKPOINT to an installed ComfyUI checkpoint filename')
        return self

    def cache_key(self, prompt: str, reference_key: str | None = None) -> str:
        exclude = {'price_micros'} | ({'seed_variant'} if not self.seed_variant else set())
        payload = {'schema': 'image-v2', 'settings': self.model_dump(exclude=exclude), 'prompt': prompt}
        if reference_key is not None:
            payload.update(reference_key=reference_key, reference_workflow='comfyui-img2img-v1', denoise=0.55)
        return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

def configured_image_settings(provider_override: str | None = None, local_config: dict | None = None) -> ImageSettings:
    local_config = local_config or {}
    provider = (provider_override or os.environ.get('IMAGE_PROVIDER', 'mock')).lower()
    if provider == 'openai':
        configured_monthly_limit()
        price = dollars_to_micros(os.environ.get('OPENAI_IMAGE_MAX_COST_USD', '0'))
        return ImageSettings(provider=provider, openai_model=os.environ.get('OPENAI_IMAGE_MODEL', ''),
                             openai_quality=os.environ.get('OPENAI_IMAGE_QUALITY', 'low'), price_micros=price)
    if provider == 'runpod':
        configured_monthly_limit()
        return ImageSettings(provider=provider, runpod_endpoint_id=local_config.get('runpod_image_endpoint_id') or os.environ.get('RUNPOD_ENDPOINT_ID', ''),
                             checkpoint=local_config.get('runpod_image_checkpoint') or os.environ.get('RUNPOD_CHECKPOINT', ''),
                             model_revision=local_config.get('runpod_image_model_revision') or os.environ.get('RUNPOD_MODEL_REVISION', ''),
                             width=os.environ.get('RUNPOD_WIDTH', '1024'), height=os.environ.get('RUNPOD_HEIGHT', '576'),
                             steps=os.environ.get('RUNPOD_STEPS', '20'),
                             price_micros=dollars_to_micros(os.environ.get('RUNPOD_IMAGE_MAX_COST_USD', '0')))
    options = {}
    if provider == 'comfyui':
        options = {'width': os.environ.get('COMFYUI_WIDTH', '1024'),
                   'height': os.environ.get('COMFYUI_HEIGHT', '576'),
                   'steps': os.environ.get('COMFYUI_STEPS', '20')}
    return ImageSettings(provider=provider, url=local_config.get('comfyui_url') or os.environ.get('COMFYUI_URL', 'http://localhost:8188'),
                         checkpoint=local_config.get('comfyui_checkpoint') or os.environ.get('COMFYUI_CHECKPOINT', ''),
                         model_revision=local_config.get('comfyui_model_revision') or os.environ.get('COMFYUI_MODEL_REVISION', ''), **options)

def read_history(client: httpx.Client, url: str, check_cancel: Callable[[], None]) -> dict:
    """Retry only idempotent reads; never resubmit generation requests."""
    def fetch():
        return bounded_json_request(client,'GET',url,check_cancel)
    return safe_read(fetch,check_cancel,time.sleep,'ComfyUI status check failed after retries')

class ImageProvider(Protocol):
    def generate(self, prompt: str, output: Path, check_cancel: Callable[[], None]) -> dict | None: ...

class MockImageProvider:
    def __init__(self, settings: ImageSettings): self.settings = settings
    def generate(self, prompt: str, output: Path, check_cancel: Callable[[], None]) -> None:
        check_cancel()
        seed_prompt = prompt if not self.settings.seed_variant else f'{prompt}\nseed-variant:{self.settings.seed_variant}'
        media.image(seed_prompt, output)

def comfy_seed(prompt: str, seed_variant: int = 0) -> int:
    seed_input = prompt if not seed_variant else f'{prompt}\nseed-variant:{seed_variant}'
    return int(hashlib.sha256(seed_input.encode()).hexdigest()[:15], 16)

class ComfyUIImageProvider:
    """Generate an image with a standard checkpoint and no arbitrary workflow nodes."""
    def __init__(self, settings: ImageSettings, timeout: float = 600):
        self.settings, self.timeout = settings, timeout

    def workflow(self, prompt: str, reference_name: str | None = None) -> dict:
        settings = self.settings
        seed = comfy_seed(prompt, settings.seed_variant)
        workflow = {
            '1': {'class_type': 'CheckpointLoaderSimple', 'inputs': {'ckpt_name': settings.checkpoint}},
            '2': {'class_type': 'CLIPTextEncode', 'inputs': {'text': prompt, 'clip': ['1', 1]}},
            '3': {'class_type': 'CLIPTextEncode', 'inputs': {'text': 'low quality, blurry, text, watermark', 'clip': ['1', 1]}},
            '4': {'class_type': 'EmptyLatentImage', 'inputs': {'width': settings.width, 'height': settings.height, 'batch_size': 1}},
            '5': {'class_type': 'KSampler', 'inputs': {'seed': seed, 'steps': settings.steps, 'cfg': 7.0, 'sampler_name': 'euler', 'scheduler': 'normal', 'denoise': 1.0, 'model': ['1', 0], 'positive': ['2', 0], 'negative': ['3', 0], 'latent_image': ['4', 0]}},
            '6': {'class_type': 'VAEDecode', 'inputs': {'samples': ['5', 0], 'vae': ['1', 2]}},
            '7': {'class_type': 'SaveImage', 'inputs': {'filename_prefix': 'novelstudio', 'images': ['6', 0]}},
        }
        if reference_name is not None:
            # Standard ComfyUI nodes; this is image-to-image conditioning, not
            # a guarantee of character identity or pose consistency.
            workflow['8'] = {'class_type':'LoadImage', 'inputs':{'image':reference_name}}
            workflow['9'] = {'class_type':'ImageScale', 'inputs':{'image':['8',0], 'upscale_method':'lanczos', 'width':settings.width, 'height':settings.height, 'crop':'center'}}
            workflow['10'] = {'class_type':'VAEEncode', 'inputs':{'pixels':['9',0], 'vae':['1',2]}}
            workflow['5']['inputs']['latent_image'] = ['10',0]
            workflow['5']['inputs']['denoise'] = 0.55
        return workflow

    def generate(self, prompt: str, output: Path, check_cancel: Callable[[], None], *, reference: Path | None = None) -> None:
        import re
        base = self.settings.url.rstrip('/')
        deadline = time.monotonic() + self.timeout
        check_cancel()
        with httpx.Client(timeout=30.0, trust_env=False, follow_redirects=False) as client:
            reference_name = None
            if reference is not None:
                with reference.open('rb') as source: data = source.read(MAX_IMAGE_BYTES + 1)
                if not data or len(data) > MAX_IMAGE_BYTES: raise RuntimeError('Reference image is empty or too large')
                check_cancel()
                filename = 'novelstudio-' + hashlib.sha256(data).hexdigest() + '.png'
                result = bounded_json_request(client,'POST',base + '/upload/image',check_cancel,files={'image':(filename, data, 'image/png')},data={'type':'input', 'overwrite':'true'})
                reference_name = result.get('name') if isinstance(result, dict) else None
                if reference_name != filename or result.get('subfolder', '') not in ('', None) or result.get('type', 'input') != 'input':
                    raise RuntimeError('ComfyUI returned an invalid reference upload response')
                check_cancel()
            # Do not retry the submission: a timeout can still mean ComfyUI accepted it.
            response = bounded_json_request(client,'POST',base + '/prompt',check_cancel,json={'prompt': self.workflow(prompt, reference_name)})
            prompt_id = response.get('prompt_id', '')
            if not isinstance(prompt_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', prompt_id):
                raise RuntimeError('ComfyUI did not return a valid prompt ID')
            while time.monotonic() < deadline:
                check_cancel()
                history = read_history(client, base + '/history/' + prompt_id, check_cancel)
                item = history.get(prompt_id)
                if item:
                    if item.get('status', {}).get('status_str') == 'error':
                        raise RuntimeError('ComfyUI could not execute the image workflow; inspect its server logs')
                    images = [img for result in item.get('outputs', {}).values() for img in result.get('images', [])]
                    if images:
                        image = images[0]
                        params = {key: image.get(key, '') for key in ('filename', 'subfolder', 'type')}
                        with client.stream('GET', base + '/view', params=params, headers={'Accept-Encoding':'identity'}) as result:
                            result.raise_for_status()
                            require_identity_encoding(result, 'ComfyUI image service')
                            chunks, total = [], 0
                            for chunk in result.iter_bytes():
                                total += len(chunk)
                                if total > MAX_IMAGE_BYTES:
                                    raise RuntimeError('ComfyUI image exceeded the 25 MB limit')
                                chunks.append(chunk)
                        try:
                            with Image.open(io.BytesIO(b''.join(chunks))) as decoded:
                                if decoded.width * decoded.height > 16_777_216:
                                    raise ValueError('image dimensions exceed the limit')
                                decoded.load()
                                decoded.convert('RGB').save(output, format='PNG')
                        except (UnidentifiedImageError, OSError, ValueError) as exc:
                            raise RuntimeError(f'ComfyUI returned an invalid image: {exc}') from exc
                        return
                    if item.get('status', {}).get('completed'):
                        raise RuntimeError('ComfyUI completed without an image')
                time.sleep(1)
        raise TimeoutError('ComfyUI did not finish before the image timeout')

class OpenAIImageProvider:
    """Image API adapter. Calls are gated and reserved by the job worker."""
    def __init__(self, settings: ImageSettings):
        self.settings = settings
        self.api_key = os.environ.get('OPENAI_API_KEY', '')
        if not self.api_key: raise RuntimeError('OPENAI_API_KEY is not configured on the worker')

    def generate(self, prompt: str, output: Path, check_cancel: Callable[[], None]) -> dict | None:
        # Enforce the safety gate at the adapter boundary as well as in the
        # worker, so another caller cannot accidentally bypass the budget policy.
        if not paid_generation_enabled():
            raise RuntimeError('Paid image generation is disabled; enable it explicitly in backend configuration')
        if len(prompt) > 8000: raise ValueError('Image prompts are limited to 8000 characters for paid generation')
        check_cancel()
        # POST requests are not retried: an interrupted response can still be billed.
        # Do not send the credential through environment-supplied proxies or
        # trust configuration; provider routing must be explicit and direct.
        with httpx.Client(timeout=300.0, trust_env=False, follow_redirects=False) as client:
            with client.stream('POST', 'https://api.openai.com/v1/images/generations',
                headers={'Authorization': 'Bearer ' + self.api_key, 'Accept-Encoding': 'identity'},
                json={'model': self.settings.openai_model, 'prompt': prompt, 'size':'1536x1024',
                      'quality':self.settings.openai_quality, 'output_format':'png', 'n':1}) as response:
                response.raise_for_status()
                require_identity_encoding(response, 'OpenAI image service')
                chunks, total = [], 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > MAX_IMAGE_BYTES * 4 // 3 + 1_000_000:
                        raise RuntimeError('OpenAI image response exceeds the size limit')
                    chunks.append(chunk)
        try:
            payload = json.loads(b''.join(chunks))
            images = payload['data']
            if not isinstance(images, list) or len(images) != 1: raise ValueError('Expected one image')
            encoded = images[0]['b64_json']
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise RuntimeError('OpenAI returned an invalid image response') from exc
        if not isinstance(encoded, str) or len(encoded) > (MAX_IMAGE_BYTES * 4 // 3 + 8):
            raise RuntimeError('OpenAI image response is missing or exceeds the image size limit')
        try:
            data = base64.b64decode(encoded, validate=True)
            with Image.open(io.BytesIO(data)) as image:
                if image.width * image.height > 16_777_216: raise ValueError('image dimensions exceed the limit')
                image.load(); image.convert('RGB').save(output, format='PNG')
        except (binascii.Error, UnidentifiedImageError, OSError, ValueError) as exc:
            raise RuntimeError('OpenAI returned an invalid image') from exc
        usage = payload.get('usage')
        return usage if isinstance(usage, dict) else None

def image_provider(settings: ImageSettings) -> ImageProvider:
    if settings.provider == 'mock': return MockImageProvider(settings)
    if settings.provider == 'comfyui': return ComfyUIImageProvider(settings)
    if settings.provider == 'runpod':
        from .runpod_image import RunpodImageProvider
        return RunpodImageProvider(settings)
    return OpenAIImageProvider(settings)
