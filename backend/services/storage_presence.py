"""Bounded, read-only presence checks for database-referenced local files."""
from pathlib import Path
from sqlalchemy import select
from ..models import ImageAsset, SoundAsset, Novel, Job

MAX_CHECKS = 5000
MAX_ISSUES = 100


def _regular_file_under(root: Path, relative: str | None) -> bool:
    if not isinstance(relative, str) or not relative or '\x00' in relative:
        return False
    path = Path(relative)
    if path.is_absolute() or any(part == '..' for part in path.parts):
        return False
    try:
        base = root.resolve(strict=True)
        current = base
        for part in path.parts:
            current = current / part
            junction = getattr(current, 'is_junction', None)
            if current.is_symlink() or (junction and junction()):
                return False
        return current.resolve(strict=True).is_relative_to(base) and current.is_file()
    except (OSError, RuntimeError, ValueError):
        return False


def inspect_references(db, root: Path, max_checks: int = MAX_CHECKS, max_issues: int = MAX_ISSUES) -> dict:
    """Check existence only; never open or decode the referenced media."""
    def records():
        specs = (
            ('image', select(ImageAsset.id, ImageAsset.name, ImageAsset.path).order_by(ImageAsset.id)),
            ('sound', select(SoundAsset.id, SoundAsset.name, SoundAsset.path).order_by(SoundAsset.id)),
            ('music', select(Novel.id, Novel.title, Novel.music_path).where(Novel.music_path.is_not(None)).order_by(Novel.id)),
            ('episode', select(Job.id, Job.chapter_id, Job.output).where(Job.status == 'completed').order_by(Job.id)),
        )
        for kind, query in specs:
            for identifier, label, path in db.execute(query).yield_per(200):
                yield kind, identifier, (f'Job {identifier}' if kind == 'episode' else str(label))[:200], path
    checked = unavailable = 0
    issues = []
    truncated = False
    for kind, identifier, label, path in records():
        if checked >= max_checks:
            truncated = True
            break
        checked += 1
        if not _regular_file_under(root, path):
            unavailable += 1
            if len(issues) < max_issues:
                issues.append({'kind': kind, 'id': identifier, 'label': label})
    return {'checked': checked, 'unavailable': unavailable, 'issues': issues,
            'truncated': truncated, 'issues_truncated': unavailable > len(issues),
            'note': 'Checks referenced primary files only. Unavailable includes missing, unsafe, or unreadable paths. Contents, hashes, playback, and other job artifacts are not checked.'}
