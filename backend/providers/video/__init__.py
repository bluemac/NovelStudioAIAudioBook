"""Video capabilities. No generative provider is enabled or implied by this module."""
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
    status = {'available': bool(local), 'reason': f'{local.provider} animation provider configured; connectivity and model compatibility are unverified.' if local else 'No local animation service configured.'}
    return {'economy': {'available': True, 'kind': 'local still-image camera effects'},
            'cinematic': status,
            'full': status,
            'lip_sync': {'available': bool(lip), 'reason': 'Local HTTP lip-sync service configured; connectivity and compatibility are unverified.' if lip else 'No local lip-sync service configured.'},
            'providers': [{'id':'local_http', 'status':'configured-unverified' if local and local.provider == 'local_http' else 'unavailable'}, {'id':'comfyui_svd', 'status':'configured-unverified' if local and local.provider == 'comfyui_svd' else 'optional', 'reason':'Image-conditioned SVD workflow; not live-verified.'},
                          {'id':'runway', 'status':'unavailable', 'reason':'Not implemented; paid generation requires an enforceable budget gate.'},
                          {'id':'kling', 'status':'unavailable', 'reason':'No authorized integration has been implemented.'}]}
