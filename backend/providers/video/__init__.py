"""Report configured video capabilities without contacting a provider."""
from typing import Protocol, Callable
from pathlib import Path

class VideoProvider(Protocol):
    def generate(self, image: Path, prompt: str, seconds: float, output: Path, check_cancel: Callable[[], None]) -> None: ...

class LipSyncProvider(Protocol):
    def synchronize(self, video: Path, speech: Path, output: Path, check_cancel: Callable[[], None]) -> None: ...

def capabilities(preferences=None):
    preferences=preferences or {}
    from .local_http import configured_local_video
    try: local = configured_local_video(preferences.get('video'),preferences.get('local_config'))
    except ValueError: local = None
    from .lip_sync import configured_lip_sync
    try: lip = configured_lip_sync(preferences.get('lip_sync'),preferences.get('local_config'))
    except ValueError: lip = None
    import os
    from ...services.costing.budget import paid_generation_enabled
    paid_keys={'runpod_hailuo':'RUNPOD_API_KEY','runway_kling':'RUNWAYML_API_SECRET'}
    available=bool(local) and (local.provider not in paid_keys or (paid_generation_enabled() and bool(os.environ.get(paid_keys[local.provider]))))
    status = {'available': available, 'reason': f'{local.provider} animation provider configured; connectivity and model compatibility are unverified.' if available else 'Animation is unavailable or paid generation is disabled.'}
    return {'economy': {'available': True, 'kind': 'local still-image camera effects'},
            'cinematic': status,
            'full': status,
            'lip_sync': {'available': bool(lip), 'reason': 'Local HTTP lip-sync service configured; connectivity and compatibility are unverified.' if lip else 'No local lip-sync service configured.'},
            'providers': [{'id':'local_http', 'status':'configured-unverified' if local and local.provider == 'local_http' else 'unavailable'}, {'id':'comfyui_svd', 'status':'configured-unverified' if local and local.provider == 'comfyui_svd' else 'optional', 'reason':'Image-conditioned SVD workflow; not live-verified.'},
                          {'id':'runpod_hailuo','status':'configured-unverified' if available and local.provider=='runpod_hailuo' else 'unavailable','reason':'Paid 6/10 second clips; live compatibility unverified.'},
                          {'id':'runway_kling','status':'configured-unverified' if available and local.provider=='runway_kling' else 'unavailable','reason':'Paid Runway Kling 3 Pro animation, audio disabled; live compatibility unverified.'},
                          {'id':'runway', 'status':'unavailable', 'reason':'Select runway_kling to use Kling 3 Pro via Runway; other Runway models are unavailable.'},
                          {'id':'kling', 'status':'unavailable', 'reason':'Select runway_kling for authorized access through Runway.'}]}
