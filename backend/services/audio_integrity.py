"""Determine and verify audio assets actually consumed by a job snapshot."""
from .image_integrity import snapshot_image_hashes


def used_audio_paths(plan, sound_paths, regenerated_sounds, music_source, music_path):
    ids = {str(cue.asset_id) for scene in plan.scenes for cue in scene.sound_cues
           if str(cue.id) not in regenerated_sounds}
    ids.update(str(cue.asset_id) for scene in plan.scenes for cue in scene.music_clips)
    try:
        paths = {f'sound:{asset_id}': sound_paths[asset_id] for asset_id in ids}
    except KeyError as exc:
        raise ValueError('A saved audio asset is unavailable') from exc
    if music_source == 'novel' and music_path:
        paths['music'] = music_path
    return paths


def snapshot_audio_hashes(root, paths, check_cancel=None):
    try: return snapshot_image_hashes(root, paths, check_cancel)
    except ValueError as exc: raise ValueError('A saved audio asset is unavailable') from exc


def verify_audio_hashes(root, paths, expected, check_cancel=None):
    if set(paths) != set(expected):
        raise ValueError('The audio snapshot is invalid; queue a new job')
    if snapshot_audio_hashes(root, paths, check_cancel) != expected:
        raise ValueError('A saved audio asset changed since this job was queued; restore it or queue a new job')
