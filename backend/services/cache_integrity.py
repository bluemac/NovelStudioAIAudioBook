"""Detect later changes to generated cache entries without regenerating them."""
import hashlib
import os
from pathlib import Path
import re
import tempfile


def regeneration_action(kind: str) -> str:
    return {'image': 'this scene for image regeneration',
            'reference': 'a new character reference generation job',
            'animation': 'a new episode job for animation',
            'lip sync': 'a new episode job for lip sync',
            'sound': 'a different sound seed after reviewing the cache'}.get(kind, 'this segment for speech regeneration')


def ensure_missing_cache_may_be_created(path: Path, kind: str):
    """Do not silently replace a previously recorded but missing cache entry."""
    sidecar = path.with_name(path.name + '.sha256')
    if sidecar.exists() or sidecar.is_symlink():
        raise ValueError(f'Cached {kind} is missing; select {regeneration_action(kind)}')


def ensure_cache_integrity(path: Path, kind: str, check_cancel=lambda: None):
    """Adopt legacy entries on first use, then detect any subsequent change.

    Call while holding the cache entry's lock. A missing sidecar does not prove
    that a legacy file was originally correct; it merely establishes a baseline.
    """
    sidecar = path.with_name(path.name + '.sha256')
    try:
        if path.is_symlink() or sidecar.is_symlink() or not path.is_file():
            raise ValueError(f'Cached {kind} is unavailable')
        digest = hashlib.sha256()
        size = 0
        with path.open('rb') as source:
            while chunk := source.read(1024 * 1024):
                check_cancel(); size += len(chunk)
                if kind in ('image', 'reference', 'sound', 'preview') and size > 25 * 1024 * 1024: raise ValueError(f'Cached {kind} exceeds the size limit')
                if kind in ('animation', 'lip sync') and size > 100 * 1024 * 1024: raise ValueError(f'Cached {kind} exceeds the size limit')
                digest.update(chunk)
        check_cancel()
        if size == 0: raise ValueError(f'Cached {kind} is empty')
        actual = digest.hexdigest()
        if sidecar.exists():
            with sidecar.open('r', encoding='ascii') as source:
                expected = source.read(66)
            if not re.fullmatch(r'[0-9a-f]{64}\n', expected) or expected.strip() != actual:
                raise ValueError(f'Cached {kind} changed; select {regeneration_action(kind)}')
            return
        with tempfile.NamedTemporaryFile(mode='w', encoding='ascii', dir=path.parent, prefix='.cache-hash-', delete=False) as output:
            temporary = Path(output.name)
            try:
                output.write(actual + '\n')
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise
        try: os.replace(temporary, sidecar)
        finally: temporary.unlink(missing_ok=True)
    except InterruptedError:
        raise
    except (OSError, UnicodeError) as exc:
        raise ValueError(f'Cached {kind} integrity could not be checked') from exc


def ensure_image_cache_integrity(path: Path, check_cancel=lambda: None):
    return ensure_cache_integrity(path, 'image', check_cancel)


def ensure_audio_cache_integrity(path: Path, check_cancel=lambda: None):
    return ensure_cache_integrity(path, 'audio', check_cancel)
