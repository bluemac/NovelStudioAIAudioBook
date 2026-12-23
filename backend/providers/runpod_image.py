"""Runpod queue-based ComfyUI adapter with explicit paid-generation opt-in."""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import os
from pathlib import Path
import re
import time
from typing import Callable

import httpx
from PIL import Image, UnidentifiedImageError

from .image import ComfyUIImageProvider, ImageSettings, MAX_IMAGE_BYTES
from .http_safety import require_identity_encoding
from .runpod_limits import MAX_REFERENCE_BYTES
from ..services.costing.budget import paid_generation_enabled
from ..jobs.retry import safe_read

MAX_RESPONSE_BYTES = MAX_IMAGE_BYTES * 4 // 3 + 1_000_000
JOB_ID = re.compile(r'[A-Za-z0-9_-]{1,128}\Z')


class RunpodImageProvider:
    """Submit a fixed ComfyUI workflow without retrying billable submissions.

    This adapter is disabled by default. Provider invoices may exceed estimates.
    It never includes the credential in persisted image settings or job snapshots.
    """
    def __init__(self, settings: ImageSettings, timeout: float = 300):
        self.settings = settings
        self.timeout = timeout

    @staticmethod
    def _json(client: httpx.Client, method: str, url: str, **kwargs) -> dict:
        headers = dict(kwargs.pop('headers', {}))
        headers['Accept-Encoding'] = 'identity'
        with client.stream(method, url, headers=headers, **kwargs) as response:
            response.raise_for_status()
            require_identity_encoding(response, 'Runpod')
            chunks, total = [], 0
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > MAX_RESPONSE_BYTES:
                    raise RuntimeError('Runpod response exceeded the size limit')
                chunks.append(chunk)
        try:
            data = json.loads(b''.join(chunks))
            if not isinstance(data, dict): raise ValueError('Expected an object')
            return data
        except (ValueError, TypeError) as exc:
            raise RuntimeError('Runpod returned invalid JSON') from exc

    def _status(self, client: httpx.Client, url: str, headers: dict, check_cancel: Callable[[], None]) -> dict:
        """Retry transient, idempotent status reads without resubmitting a job."""
        return safe_read(lambda:self._json(client,'GET',url,headers=headers),check_cancel,time.sleep,
                         'Runpod status check failed; the job may still incur charges')

    def generate(self, prompt: str, output: Path, check_cancel: Callable[[], None], *, remote_id: str | None = None, on_submitted: Callable[[str], None] | None = None, reference: Path | None = None) -> None:
        if not paid_generation_enabled():
            raise RuntimeError('Paid image generation is disabled; enable it explicitly in backend configuration')
        if not 0 < len(prompt.strip()) <= 8000: raise ValueError('Image prompts must contain 1 to 8000 characters')
        key = os.environ.get('RUNPOD_API_KEY', '')
        if not key: raise RuntimeError('RUNPOD_API_KEY is not configured on the worker')
        if remote_id is not None and not JOB_ID.fullmatch(remote_id): raise ValueError('Invalid Runpod job ID')
        if remote_id is None and on_submitted is None: raise RuntimeError('A durable submission callback is required')
        check_cancel()
        base = f'https://api.runpod.ai/v2/{self.settings.runpod_endpoint_id}'
        headers = {'Authorization': 'Bearer ' + key}
        reference_name = None
        input_images = []
        if reference is not None and remote_id is None:
            try:
                with reference.open('rb') as source:
                    data = source.read(MAX_REFERENCE_BYTES + 1)
                if not data or len(data) > MAX_REFERENCE_BYTES:
                    raise ValueError('Reference image exceeds 6 MiB')
                with Image.open(io.BytesIO(data)) as image:
                    if image.format != 'PNG' or image.width * image.height > 16_777_216:
                        raise ValueError('Unsupported reference image')
                    image.verify()
            except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
                raise RuntimeError('RunPod reference must be a valid PNG at most 6 MiB') from exc
            reference_name = 'novelstudio-' + hashlib.sha256(data).hexdigest() + '.png'
            input_images = [{'name':reference_name, 'image':base64.b64encode(data).decode('ascii')}]
        input_data = {'workflow': ComfyUIImageProvider(self.settings).workflow(prompt, reference_name)}
        if input_images:
            input_data['images'] = input_images
        body = {'input': input_data}
        if remote_id is None and len(json.dumps(body, ensure_ascii=True).encode('utf-8')) > 9_500_000:
            raise RuntimeError('RunPod reference request exceeds the supported size limit')
        check_cancel()
        job_id = remote_id
        completed = False
        with httpx.Client(timeout=30, trust_env=False, follow_redirects=False) as client:
            try:
                if job_id is None:
                    # The worker records a durable intent before this potentially billable POST.
                    submitted = self._json(client, 'POST', base + '/run', headers=headers, json=body)
                    candidate = submitted.get('id')
                    if not isinstance(candidate, str) or not JOB_ID.fullmatch(candidate):
                        raise RuntimeError('Runpod did not return a valid job ID; submission outcome is uncertain')
                    job_id = candidate
                    on_submitted(job_id)
                deadline = time.monotonic() + self.timeout
                while time.monotonic() < deadline:
                    check_cancel()
                    status = self._status(client, base + '/status/' + job_id, headers, check_cancel)
                    state = status.get('status')
                    if state == 'COMPLETED':
                        completed = True
                        result = status.get('output')
                        images = result.get('images', []) if isinstance(result, dict) else []
                        if not isinstance(images, list) or len(images) != 1 or not isinstance(images[0], dict):
                            raise RuntimeError('Runpod completed without exactly one image')
                        image = images[0]
                        encoded = image.get('data')
                        if image.get('type') != 'base64' or not isinstance(encoded, str) or len(encoded) > MAX_IMAGE_BYTES * 4 // 3 + 8:
                            raise RuntimeError('Runpod returned an unsupported or oversized image')
                        try:
                            decoded = base64.b64decode(encoded, validate=True)
                            with Image.open(io.BytesIO(decoded)) as img:
                                if img.width * img.height > 16_777_216: raise ValueError('image dimensions exceed limit')
                                img.load()
                                img.convert('RGB').save(output, format='PNG')
                        except (binascii.Error, UnidentifiedImageError, OSError, ValueError) as exc:
                            raise RuntimeError('Runpod returned an invalid image') from exc
                        return
                    if state in ('FAILED', 'CANCELLED', 'TIMED_OUT'):
                        completed = True
                        raise RuntimeError(f'Runpod image job ended with status {state}')
                    if state not in ('IN_QUEUE', 'IN_PROGRESS'):
                        raise RuntimeError('Runpod returned an unrecognized image job status')
                    time.sleep(1)
                raise TimeoutError('Runpod image job timed out; charges may still apply')
            except InterruptedError:
                if job_id and not completed:
                    # Cancellation is best effort; an uncertain request remains reserved.
                    try: self._json(client, 'POST', base + '/cancel/' + job_id, headers=headers)
                    except (httpx.HTTPError, RuntimeError): pass
                raise
