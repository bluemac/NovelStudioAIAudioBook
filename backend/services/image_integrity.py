"""Integrity checks for locally stored, user-authorized illustration assets."""
import hashlib
from pathlib import Path


def snapshot_image_hashes(root: Path, paths: dict[str, str], check_cancel=None) -> dict[str, str]:
    root = root.resolve()
    hashes = {}
    by_path = {}
    for asset_id, relative in paths.items():
        try:
            path = (root / relative).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise ValueError('A saved illustration is unavailable')
            if path not in by_path:
                digest = hashlib.sha256()
                with path.open('rb') as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                        if check_cancel: check_cancel()
                        digest.update(chunk)
                if check_cancel: check_cancel()
                by_path[path] = digest.hexdigest()
            hashes[str(asset_id)] = by_path[path]
        except InterruptedError:
            raise
        except (OSError, TypeError) as exc:
            raise ValueError('A saved illustration is unavailable') from exc
    return hashes


def verify_image_hashes(root: Path, paths: dict[str, str], expected: dict[str, str], check_cancel=None) -> None:
    if set(paths) != set(expected):
        raise ValueError('The illustration snapshot is invalid; queue a new job')
    if snapshot_image_hashes(root, paths, check_cancel) != expected:
        raise ValueError('A saved illustration changed since this job was queued; restore it or queue a new job')
