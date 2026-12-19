"""Explicit, read-only local provider checks; never submit generation requests."""
import os
import shutil

import httpx

from ..providers.director import configured_director, OllamaDirector
from ..providers.image import configured_image_settings


def result(status: str, detail: str) -> dict[str, str]:
    return {'status': status, 'detail': detail}


def provider_status() -> dict[str, dict[str, str]]:
    checks = {}
    try:
        director = configured_director()
        if isinstance(director, OllamaDirector):
            try:
                response = httpx.get(director.url + '/api/tags', timeout=3, trust_env=False, follow_redirects=False)
                response.raise_for_status()
                models = response.json()['models']
                if not isinstance(models, list): raise ValueError('invalid model list')
                names = [item['name'] for item in models if isinstance(item, dict) and isinstance(item.get('name'), str)]
                model = director.model if ':' in director.model else director.model + ':latest'
                installed = any((name if ':' in name else name + ':latest') == model for name in names)
                checks['director'] = result('available' if installed else 'unavailable', 'Ollama is reachable and the configured model is listed.' if installed else 'Ollama is reachable, but the configured model is not listed.')
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                checks['director'] = result('unavailable', 'Could not verify the local Ollama service and model list.')
        else:
            checks['director'] = result('available', 'Offline rule-based Director; review speaker attribution.')
    except (ValueError, TypeError):
        checks['director'] = result('invalid configuration', 'Check the Director provider, local URL, model, and timeout in backend settings.')

    if os.environ.get('IMAGE_PROVIDER', 'mock').lower() in ('openai', 'runpod'):
        checks['image'] = result('disabled', 'Paid image generation is disabled; strict provider billing limits cannot be guaranteed.')
    else:
        try:
            settings = configured_image_settings()
            if settings.provider == 'mock':
                checks['image'] = result('available', 'Offline storyboard placeholders; uploaded illustrations can also be used.')
            else:
                try:
                    response = httpx.get(settings.url.rstrip('/') + '/object_info/CheckpointLoaderSimple', timeout=3, trust_env=False, follow_redirects=False)
                    response.raise_for_status()
                    choices = response.json()['CheckpointLoaderSimple']['input']['required']['ckpt_name'][0]
                    if not isinstance(choices, list) or not all(isinstance(x, str) for x in choices): raise ValueError('invalid checkpoint list')
                    installed = settings.checkpoint in choices
                    checks['image'] = result('available' if installed else 'unavailable', 'ComfyUI is reachable and the configured checkpoint is listed.' if installed else 'ComfyUI is reachable, but the configured checkpoint is not listed.')
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                    checks['image'] = result('unavailable', 'Could not verify the local ComfyUI service and checkpoint list.')
        except (ValueError, TypeError):
            checks['image'] = result('invalid configuration', 'Check the image provider, local URL, and checkpoint in backend settings.')

    voice = 'espeak-ng' if shutil.which('espeak-ng') else 'say' if shutil.which('say') else None
    checks['voice'] = result('available' if voice else 'unavailable', f'Local speech engine: {voice}.' if voice else 'Install espeak-ng or macOS system speech.')
    render_ready = all(shutil.which(os.environ.get(name, default)) for name, default in [('FFMPEG', 'ffmpeg'), ('FFPROBE', 'ffprobe')])
    checks['render'] = result('available' if render_ready else 'unavailable', 'FFmpeg and FFprobe executables found.' if render_ready else 'FFmpeg and FFprobe executables must both be available to the backend and worker.')
    return checks
