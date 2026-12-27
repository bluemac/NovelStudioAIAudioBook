"""Explicit, read-only local provider checks; never submit generation requests."""
import os
import platform
import shutil

import httpx

from ..providers.director import configured_director, OllamaDirector, LocalChatDirector
from ..providers.image import configured_image_settings
from ..providers.voice import configured_voice_settings
from ..providers.http_safety import bounded_json_request
from .costing.budget import paid_generation_enabled


def result(status: str, detail: str) -> dict[str, str]:
    return {'status': status, 'detail': detail}


def status_json(url):
    with httpx.Client(timeout=3, trust_env=False, follow_redirects=False) as client:
        return bounded_json_request(client, 'GET', url)


def provider_status(preferences=None) -> dict[str, dict[str, str]]:
    preferences = preferences or {}
    checks = {}
    try:
        director = configured_director(preferences.get('director'), preferences.get('local_config'))
        from ..providers.runpod_director import RunpodDirector
        if isinstance(director, RunpodDirector):
            label={'OPENAI_API_KEY':'OpenAI','ANTHROPIC_API_KEY':'Anthropic'}.get(director.credential_env,'RunPod')
            if not paid_generation_enabled(): checks['director']=result('disabled','Paid Director analysis is disabled in backend configuration.')
            elif not os.environ.get(director.credential_env): checks['director']=result('invalid configuration',f'Set the {label} credential in backend configuration.')
            else: checks['director']=result('configured',f'Paid {label} Director configured; connectivity and output quality are unverified.')
        elif isinstance(director, LocalChatDirector):
            checks['director'] = result('configured', 'Local chat endpoint configured; connectivity and model availability have not been checked.')
        elif isinstance(director, OllamaDirector):
            try:
                models = status_json(director.url + '/api/tags')['models']
                if not isinstance(models, list): raise ValueError('invalid model list')
                names = [item['name'] for item in models if isinstance(item, dict) and isinstance(item.get('name'), str)]
                model = director.model if ':' in director.model else director.model + ':latest'
                installed = any((name if ':' in name else name + ':latest') == model for name in names)
                checks['director'] = result('available' if installed else 'unavailable', 'Ollama is reachable and the configured model is listed.' if installed else 'Ollama is reachable, but the configured model is not listed.')
            except (httpx.HTTPError, RuntimeError, ValueError, KeyError, TypeError):
                checks['director'] = result('unavailable', 'Could not verify the local Ollama service and model list.')
        else:
            checks['director'] = result('available', 'Offline rule-based Director; review speaker attribution.')
    except (ValueError, TypeError):
        checks['director'] = result('invalid configuration', 'Check the Director provider, local URL, model, and timeout in backend settings.')

    if (preferences.get('image') or os.environ.get('IMAGE_PROVIDER', 'mock')).lower() in ('openai', 'runpod'):
        if not paid_generation_enabled():
            checks['image'] = result('disabled', 'Paid image generation is disabled; opt in explicitly in backend configuration.')
        else:
            try:
                settings = configured_image_settings(preferences.get('image'), preferences.get('local_config'))
                key = 'RUNPOD_API_KEY' if settings.provider == 'runpod' else 'OPENAI_API_KEY'
                checks['image'] = result('configured' if os.environ.get(key) else 'invalid configuration',
                    'Paid provider configured; connectivity and actual charges are unverified.' if os.environ.get(key) else 'Set the provider credential in backend configuration.')
            except (ValueError, TypeError):
                checks['image'] = result('invalid configuration', 'Check the paid image model, endpoint, pricing, and monthly budget in backend configuration.')
    else:
        try:
            settings = configured_image_settings(preferences.get('image'), preferences.get('local_config'))
            if settings.provider == 'mock':
                checks['image'] = result('available', 'Offline storyboard placeholders; uploaded illustrations can also be used.')
            else:
                try:
                    choices = status_json(settings.url.rstrip('/') + '/object_info/CheckpointLoaderSimple')['CheckpointLoaderSimple']['input']['required']['ckpt_name'][0]
                    if not isinstance(choices, list) or not all(isinstance(x, str) for x in choices): raise ValueError('invalid checkpoint list')
                    installed = settings.checkpoint in choices
                    checks['image'] = result('available' if installed else 'unavailable', 'ComfyUI is reachable and the configured checkpoint is listed.' if installed else 'ComfyUI is reachable, but the configured checkpoint is not listed.')
                except (httpx.HTTPError, RuntimeError, ValueError, KeyError, IndexError, TypeError):
                    checks['image'] = result('unavailable', 'Could not verify the local ComfyUI service and checkpoint list.')
        except (ValueError, TypeError):
            checks['image'] = result('invalid configuration', 'Check the image provider, local URL, and checkpoint in backend settings.')

    try:
        voice_settings = configured_voice_settings(preferences.get('voice'), preferences.get('local_config'))
    except ValueError as exc:
        # Messages from Piper configuration validation do not contain paths or
        # credentials. Other providers may include Pydantic input values.
        detail = str(exc) if type(exc) is ValueError and (preferences.get('voice') or os.environ.get('VOICE_PROVIDER', '')).lower() == 'piper' else 'Check local voice provider settings.'
        checks['voice'] = result('invalid configuration', detail)
        voice_settings = None
    voice = 'espeak-ng' if shutil.which('espeak-ng') else 'say' if shutil.which('say') else None
    if voice_settings and voice_settings.provider == 'local_http':
        checks['voice'] = result('configured', 'Local voice service configured; connectivity has not been checked.')
    elif voice_settings and voice_settings.provider == 'piper':
        checks['voice'] = result('configured', 'Piper executable and voice models found; synthesis has not been checked.')
    elif voice_settings and voice_settings.provider == 'elevenlabs':
        if not paid_generation_enabled():
            checks['voice'] = result('disabled', 'Paid speech is disabled; opt in explicitly in backend configuration.')
        elif not os.environ.get('ELEVENLABS_API_KEY'):
            checks['voice'] = result('invalid configuration', 'Set the ElevenLabs credential in backend configuration.')
        else:
            checks['voice'] = result('configured', 'Paid speech is configured but live compatibility is unverified. Episode and preview generation require separate approval.')
    elif voice_settings and voice_settings.provider == 'runpod_voice':
        if not paid_generation_enabled(): checks['voice']=result('disabled','Paid RunPod speech is disabled in backend configuration.')
        elif not os.environ.get('RUNPOD_API_KEY'): checks['voice']=result('invalid configuration','Set the RunPod credential in backend configuration.')
        else: checks['voice']=result('configured','Paid RunPod episode speech and previews configured; live compatibility is unverified.')
    elif voice_settings and voice_settings.provider == 'openai_realtime':
        if not paid_generation_enabled(): checks['voice']=result('disabled','Paid OpenAI speech is disabled in backend configuration.')
        elif not os.environ.get('OPENAI_API_KEY'): checks['voice']=result('invalid configuration','Set the OpenAI credential in backend configuration.')
        else: checks['voice']=result('configured','Paid OpenAI Realtime speech configured; live compatibility and fidelity are unverified.')
    elif voice_settings:
        checks['voice'] = result('available' if voice else 'unavailable', f'Local speech engine: {voice}.' if voice else 'Install espeak-ng or macOS system speech.')
    from ..providers.video.local_http import configured_local_video
    video_name = preferences.get('video') or os.environ.get('VIDEO_PROVIDER', 'none')
    if video_name == 'none':
        checks['animation'] = result('disabled', 'Still-image camera effects are available; no animation provider is selected.')
    elif video_name in ('runpod_hailuo', 'runway_kling') and not paid_generation_enabled():
        checks['animation'] = result('disabled', 'Paid animation is disabled in backend configuration.')
    else:
        try:
            video = configured_local_video(video_name, preferences.get('local_config'))
            key = {'runpod_hailuo': 'RUNPOD_API_KEY', 'runway_kling': 'RUNWAYML_API_SECRET'}.get(video_name)
            if not video:
                checks['animation'] = result('invalid configuration', 'Select a supported animation provider.')
            elif key and not os.environ.get(key):
                checks['animation'] = result('invalid configuration', 'Set the animation provider credential in backend configuration.')
            else:
                checks['animation'] = result('configured', 'Animation provider configured; connectivity, model compatibility and playback are unverified.')
        except (ValueError, TypeError):
            checks['animation'] = result('invalid configuration', 'Check the animation endpoint, model, output host and pricing in backend configuration.')
    render_ready = all(shutil.which(os.environ.get(name, default)) for name, default in [('FFMPEG', 'ffmpeg'), ('FFPROBE', 'ffprobe')])
    checks['render'] = result('available' if render_ready else 'unavailable', 'FFmpeg and FFprobe executables found.' if render_ready else 'FFmpeg and FFprobe executables must both be available to the backend and worker.')
    if platform.system() != 'Darwin':
        checks['hardware encoder'] = result('unverified', 'This backend is not running on macOS. VideoToolbox requires a native macOS worker; Linux containers cannot access it. Use libx264 for a containerized worker.')
    elif not render_ready:
        checks['hardware encoder'] = result('unverified', 'FFmpeg or FFprobe was not found on this backend. The worker needs both before using VideoToolbox.')
    else:
        checks['hardware encoder'] = result('unverified', 'Native macOS backend detected. Worker configuration, FFmpeg build and hardware support have not been tested. Use libx264 if encoding fails.')
    return checks
