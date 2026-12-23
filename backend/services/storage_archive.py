"""Offline storage backup with SQLite snapshots and bounded, checked restore.

Stop the API and worker before use: SQLite's backup API cannot make the rest of
an actively changing asset directory consistent with its database snapshot.
Archives contain private story text and assets; protect them accordingly.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import stat
import tempfile
import unicodedata
import zipfile
from ..jobs.single_worker import exclusive_worker
from ..storage_state import INCOMPLETE_RESTORE_MARKER

MAX_FILES = 20_000
MAX_FILE_BYTES = 4_000_000_000
MAX_TOTAL_BYTES = 20_000_000_000
MAX_MANIFEST_BYTES = 8_000_000
CHUNK = 1024 * 1024
RUNTIME_FILES = frozenset({'novelstudio.db-wal', 'novelstudio.db-shm', 'novelstudio.db-journal', '.worker.lock', INCOMPLETE_RESTORE_MARKER})


def _is_link_or_junction(path: Path) -> bool:
    # Junctions can be traversed by os.walk on Windows even with followlinks=False.
    junction = getattr(path, 'is_junction', None)
    return path.is_symlink() or bool(junction and junction())


def _safe_name(name: str) -> bool:
    if not name or len(name) > 4096 or '\\' in name or '\x00' in name:
        return False
    path = PurePosixPath(name)
    if path.is_absolute():
        return False
    reserved = {'CON', 'PRN', 'AUX', 'NUL', 'CLOCK$', 'CONIN$', 'CONOUT$'} | {
        f'{prefix}{number}' for prefix in ('COM', 'LPT') for number in range(1, 10)}
    parts = name.split('/')
    if len(parts) > 128:
        return False
    for part in parts:
        if not part or part in ('.', '..') or part.endswith((' ', '.')):
            return False
        if any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF or char in '<>:"|?*' for char in part):
            return False
        if len(part.encode('utf-8')) > 255:
            return False
        if unicodedata.normalize('NFKC', part.split('.')[0]).upper() in reserved:
            return False
    return True


def _check_portable_tree(names: set[str]) -> None:
    for name in names:
        prefix = ''
        for part in name.split('/')[:-1]:
            prefix = f'{prefix}/{part}' if prefix else part
            if prefix in names:
                raise ValueError('File and directory names conflict on other platforms')


def _check_database(connection: sqlite3.Connection) -> None:
    if connection.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
        raise ValueError('SQLite database failed integrity checking')
    # Keep this minimal so older databases can still be restored and migrated.
    for table, columns in {'novels': {'id', 'title'}, 'chapters': {'id', 'novel_id'}, 'jobs': {'id', 'chapter_id'}}.items():
        present = {row[1] for row in connection.execute(f'PRAGMA table_info({table})')}
        if not columns.issubset(present):
            raise ValueError('Database does not contain the expected NovelStudio tables')


def _source_files(root: Path):
    files = []
    portable_names = set()
    def fail(error):
        raise error
    for directory, dirs, names in os.walk(root, followlinks=False, onerror=fail):
        base = Path(directory)
        for name in dirs:
            if _is_link_or_junction(base / name):
                raise ValueError('Storage contains a symbolic-link or junction directory; backup stopped')
        for name in names:
            path = base / name
            relative = path.relative_to(root).as_posix()
            if relative.casefold() in RUNTIME_FILES:
                if relative not in RUNTIME_FILES:
                    raise ValueError('A storage file conflicts with a runtime sidecar name')
                if _is_link_or_junction(path) or not stat.S_ISREG(path.lstat().st_mode):
                    raise ValueError('A storage runtime file is a symbolic link or non-regular file')
                continue
            if not _safe_name(relative):
                raise ValueError('Storage contains an unsupported file name')
            portable = unicodedata.normalize('NFC', relative).casefold()
            if portable in portable_names:
                raise ValueError('Storage contains file names that conflict on other platforms')
            portable_names.add(portable)
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('Storage contains a symbolic link or non-regular file; backup stopped')
            if info.st_size > MAX_FILE_BYTES:
                raise ValueError('A storage file exceeds the backup limit')
            files.append((relative, path))
            if len(files) > MAX_FILES:
                raise ValueError('Storage contains too many files for one backup')
    _check_portable_tree(portable_names)
    return sorted(files)


def create_backup(storage: Path, destination: Path) -> None:
    if _is_link_or_junction(storage) or not storage.is_dir():
        raise ValueError('Choose a real storage directory')
    marker = storage / INCOMPLETE_RESTORE_MARKER
    if marker.exists() or _is_link_or_junction(marker):
        raise ValueError('Storage contains an incomplete restore; inspect it before backing up')
    if _is_link_or_junction(storage / '.worker.lock'):
        raise ValueError('Worker lock is a symbolic link; backup stopped')
    # Prevent a NovelStudio worker from changing assets during the snapshot.
    # The API and any other storage writers must still be stopped separately.
    with exclusive_worker(storage):
        _create_backup(storage, destination)


def _create_backup(storage: Path, destination: Path) -> None:
    root = storage.resolve()
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError('Backup destination already exists')
    if destination.resolve().is_relative_to(root):
        raise ValueError('Save the backup outside the storage directory')
    if not destination.parent.is_dir():
        raise ValueError('Backup destination directory does not exist')
    files = _source_files(root)
    if not any(name == 'novelstudio.db' for name, _ in files):
        raise ValueError('Storage does not contain novelstudio.db')
    with tempfile.TemporaryDirectory(prefix='novelstudio-backup-') as temp:
        snapshot = Path(temp) / 'novelstudio.db'
        if not stat.S_ISREG((root / 'novelstudio.db').lstat().st_mode):
            raise ValueError('The database became a symbolic link or non-regular file')
        source = sqlite3.connect((root / 'novelstudio.db').as_uri() + '?mode=ro', uri=True)
        try:
            target = sqlite3.connect(snapshot)
            try:
                source.backup(target)
                _check_database(target)
            finally:
                target.close()
        finally:
            source.close()
        fd, tmpname = tempfile.mkstemp(prefix='.novelstudio-backup-', dir=destination.parent)
        os.close(fd)
        tmp = Path(tmpname)
        try:
            entries, total = [], 0
            with zipfile.ZipFile(tmp, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
                for name, original in files:
                    path = snapshot if name == 'novelstudio.db' else original
                    before = path.lstat()
                    if not stat.S_ISREG(before.st_mode):
                        raise ValueError('A storage file became a symbolic link or non-regular file')
                    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
                    with os.fdopen(os.open(path, flags), 'rb') as src, archive.open('files/' + name, 'w', force_zip64=True) as out:
                        opened = os.fstat(src.fileno())
                        if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                            raise ValueError('A storage file changed while backup started')
                        digest, size = hashlib.sha256(), 0
                        while chunk := src.read(CHUNK):
                            size += len(chunk); total += len(chunk)
                            if size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                                raise ValueError('Backup exceeds the size limit')
                            digest.update(chunk); out.write(chunk)
                        after = os.fstat(src.fileno())
                        if (after.st_size, after.st_mtime_ns) != (opened.st_size, opened.st_mtime_ns) or size != opened.st_size:
                            raise ValueError('A storage file changed during backup; stop the application and retry')
                    entries.append({'path': name, 'size': size, 'sha256': digest.hexdigest()})
                manifest = json.dumps({'version': 1, 'files': entries}, separators=(',', ':')).encode('utf-8')
                if len(manifest) > MAX_MANIFEST_BYTES:
                    raise ValueError('Backup manifest is too large')
                archive.writestr('manifest.json', manifest)
            # A hard link creates the final name atomically without overwriting it.
            os.link(tmp, destination)
        finally:
            tmp.unlink(missing_ok=True)


def restore_backup(archive_path: Path, destination: Path) -> None:
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError('Restore destination already exists')
    if not destination.parent.is_dir():
        raise ValueError('Restore parent directory does not exist')
    with zipfile.ZipFile(archive_path, 'r') as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        if len(names) != len(set(names)) or len(names) > MAX_FILES + 1 or 'manifest.json' not in names:
            raise ValueError('Backup contains duplicate, missing or excessive entries')
        # Version 1 archives are stored without compression; rejecting other
        # encodings also avoids expanding unexpected compressed payloads.
        if any(info.compress_type != zipfile.ZIP_STORED or info.compress_size != info.file_size for info in infos):
            raise ValueError('Backup uses an unsupported compression method')
        manifest_info = archive.getinfo('manifest.json')
        if manifest_info.file_size > MAX_MANIFEST_BYTES:
            raise ValueError('Backup manifest is too large')
        try:
            with archive.open(manifest_info) as manifest_file:
                raw_manifest = manifest_file.read(MAX_MANIFEST_BYTES + 1)
            if len(raw_manifest) > MAX_MANIFEST_BYTES:
                raise ValueError('Backup manifest is too large')
            manifest = json.loads(raw_manifest)
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise ValueError('Backup manifest is invalid or too large') from exc
        if not isinstance(manifest, dict) or set(manifest) != {'version', 'files'} or type(manifest['version']) is not int or manifest['version'] != 1 or not isinstance(manifest['files'], list):
            raise ValueError('Backup manifest is invalid')
        entries = manifest['files']
        if not entries or len(entries) > MAX_FILES:
            raise ValueError('Backup manifest has an invalid file count')
        wanted, portable_names, total = {}, set(), 0
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {'path', 'size', 'sha256'}:
                raise ValueError('Backup manifest has an invalid entry')
            name, size, digest = entry['path'], entry['size'], entry['sha256']
            if not isinstance(name, str) or not _safe_name(name) or name.casefold() in RUNTIME_FILES or name in wanted or type(size) is not int or not 0 <= size <= MAX_FILE_BYTES:
                raise ValueError('Backup manifest has an unsafe path or size')
            portable = unicodedata.normalize('NFC', name).casefold()
            if portable in portable_names:
                raise ValueError('Backup has file names that conflict on other platforms')
            portable_names.add(portable)
            if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                raise ValueError('Backup manifest has an invalid checksum')
            total += size
            if total > MAX_TOTAL_BYTES:
                raise ValueError('Backup exceeds the restore size limit')
            wanted[name] = entry
        _check_portable_tree(portable_names)
        if 'novelstudio.db' not in wanted or set(names) != {'manifest.json'} | {'files/' + name for name in wanted}:
            raise ValueError('Backup contents do not match the manifest')
        for name, entry in wanted.items():
            info = archive.getinfo('files/' + name)
            mode = info.external_attr >> 16
            if info.is_dir() or (mode and stat.S_ISLNK(mode)) or info.file_size != entry['size']:
                raise ValueError('Backup contains an invalid file entry')
        # Creating an exclusive directory prevents overwriting an existing project.
        # On an I/O error it is intentionally left for inspection, not removed.
        destination.mkdir(mode=0o700)
        marker = destination / INCOMPLETE_RESTORE_MARKER
        try:
            with marker.open('x', encoding='utf-8') as file:
                file.write('Restore has not completed. Inspect this directory before use.\n')
        except OSError:
            # Remove only an empty directory we just created; preserve anything
            # another process may have placed there in the meantime.
            try: destination.rmdir()
            except OSError: pass
            raise
        for name, entry in wanted.items():
            target = destination.joinpath(*name.split('/'))
            target.parent.mkdir(parents=True, exist_ok=True)
            digest, size = hashlib.sha256(), 0
            with archive.open('files/' + name) as source, target.open('xb') as out:
                while chunk := source.read(CHUNK):
                    size += len(chunk)
                    if size > entry['size']:
                        raise ValueError('Backup file exceeds its recorded size')
                    digest.update(chunk); out.write(chunk)
            if size != entry['size'] or digest.hexdigest() != entry['sha256']:
                raise ValueError('Backup file failed checksum validation')
        connection = sqlite3.connect((destination / 'novelstudio.db').as_uri() + '?mode=ro', uri=True)
        try:
            _check_database(connection)
        finally:
            connection.close()
        marker.unlink()
