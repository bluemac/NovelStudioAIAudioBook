import hashlib
import json
import sqlite3
import zipfile
import pytest
from backend.services.storage_archive import create_backup, restore_backup


def project(path):
    path.mkdir()
    db = sqlite3.connect(path / 'novelstudio.db')
    db.execute('CREATE TABLE novels (id INTEGER PRIMARY KEY, title TEXT)')
    db.execute('CREATE TABLE chapters (id INTEGER PRIMARY KEY, novel_id INTEGER)')
    db.execute('CREATE TABLE jobs (id INTEGER PRIMARY KEY, chapter_id INTEGER)')
    db.execute('INSERT INTO novels (title) VALUES (?)', ('A private story',))
    db.commit(); db.close()
    (path / 'episodes').mkdir()
    (path / 'episodes' / 'asset.txt').write_text('original asset')
    return path


def make_archive(path, files):
    entries = [{'path': name, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()} for name, data in files.items()]
    with zipfile.ZipFile(path, 'w') as archive:
        for name, data in files.items(): archive.writestr('files/' + name, data)
        archive.writestr('manifest.json', json.dumps({'version': 1, 'files': entries}))


def test_backup_restores_database_and_assets_without_overwriting(tmp_path):
    source = project(tmp_path / 'source')
    archive = tmp_path / 'backup.zip'
    create_backup(source, archive)
    (source / 'episodes' / 'asset.txt').write_text('changed afterward')
    restored = tmp_path / 'restored'
    restore_backup(archive, restored)
    assert (restored / 'episodes' / 'asset.txt').read_text() == 'original asset'
    assert not (restored / '.novelstudio-restore-incomplete').exists()
    with sqlite3.connect(restored / 'novelstudio.db') as db:
        assert db.execute('SELECT title FROM novels').fetchone() == ('A private story',)
    with pytest.raises(FileExistsError): restore_backup(archive, restored)
    with pytest.raises(FileExistsError): create_backup(source, archive)
    assert (restored / 'episodes' / 'asset.txt').read_text() == 'original asset'


def test_backup_rejects_inside_destination_and_symlinks(tmp_path):
    source = project(tmp_path / 'source')
    with pytest.raises(ValueError, match='outside'):
        create_backup(source, source / 'backup.zip')
    try: (source / 'link').symlink_to(source / 'episodes', target_is_directory=True)
    except (OSError, NotImplementedError): pytest.skip('Symlinks unavailable')
    with pytest.raises(ValueError, match='symbolic-link or junction'):
        create_backup(source, tmp_path / 'backup.zip')
    assert not (tmp_path / 'backup.zip').exists()


def test_restore_rejects_traversal_and_checksum_tampering(tmp_path):
    archive = tmp_path / 'evil.zip'
    make_archive(archive, {'novelstudio.db': b'db', '../escape': b'bad'})
    with pytest.raises(ValueError, match='unsafe path'):
        restore_backup(archive, tmp_path / 'restore')
    assert not (tmp_path / 'restore').exists() and not (tmp_path / 'escape').exists()
    source = project(tmp_path / 'source'); good = tmp_path / 'good.zip'; create_backup(source, good)
    with zipfile.ZipFile(good) as original:
        payload = {name: original.read(name) for name in original.namelist()}
    payload['files/episodes/asset.txt'] = b'tampered data!'
    broken = tmp_path / 'broken.zip'
    with zipfile.ZipFile(broken, 'w') as target:
        for name, data in payload.items(): target.writestr(name, data)
    with pytest.raises(ValueError, match='checksum'):
        restore_backup(broken, tmp_path / 'partial')
    assert (tmp_path / 'partial' / '.novelstudio-restore-incomplete').is_file()
    assert not (tmp_path / 'escape').exists()


def test_restore_rejects_duplicate_and_extra_entries(tmp_path):
    archive = tmp_path / 'extra.zip'
    make_archive(archive, {'novelstudio.db': b'db'})
    with zipfile.ZipFile(archive, 'a') as file: file.writestr('unexpected', 'extra')
    with pytest.raises(ValueError, match='do not match'):
        restore_backup(archive, tmp_path / 'restore')
    assert not (tmp_path / 'restore').exists()


def test_backup_refuses_running_worker_and_symlinked_destination(tmp_path):
    from backend.jobs.single_worker import exclusive_worker, WorkerAlreadyRunning
    source = project(tmp_path / 'source')
    with exclusive_worker(source):
        with pytest.raises(WorkerAlreadyRunning):
            create_backup(source, tmp_path / 'locked.zip')
    assert not (tmp_path / 'locked.zip').exists()
    try: (tmp_path / 'alias').symlink_to(source, target_is_directory=True)
    except (OSError, NotImplementedError): pytest.skip('Symlinks unavailable')
    with pytest.raises(ValueError, match='outside'):
        create_backup(source, tmp_path / 'alias' / 'backup.zip')
    assert not (source / 'backup.zip').exists()


def test_failed_archive_publication_never_overwrites_or_leaves_output(tmp_path, monkeypatch):
    from backend.services import storage_archive
    source = project(tmp_path / 'source')
    destination = tmp_path / 'backup.zip'
    def fail(*args): raise OSError('storage unavailable')
    monkeypatch.setattr(storage_archive.os, 'link', fail)
    with pytest.raises(OSError): create_backup(source, destination)
    assert not destination.exists()
    assert not list(tmp_path.glob('.novelstudio-backup-*'))


def test_backup_cli_round_trip_with_synthetic_data(tmp_path):
    import subprocess
    import sys
    source = project(tmp_path / 'source')
    archive, restored = tmp_path / 'backup.zip', tmp_path / 'restore'
    backup = subprocess.run([sys.executable, '-m', 'scripts.storage_archive', 'backup', str(source), str(archive)], capture_output=True, text=True)
    assert backup.returncode == 0, backup.stderr
    restore = subprocess.run([sys.executable, '-m', 'scripts.storage_archive', 'restore', str(archive), str(restored)], capture_output=True, text=True)
    assert restore.returncode == 0, restore.stderr
    assert (restored / 'episodes' / 'asset.txt').read_text() == 'original asset'


def test_backup_rejects_file_swapped_for_symlink_during_scan(tmp_path, monkeypatch):
    from backend.services import storage_archive
    source = project(tmp_path / 'source')
    outside = tmp_path / 'outside'; outside.write_text('outside data')
    real_scan = storage_archive._source_files
    def swap(root):
        files = real_scan(root)
        asset = root / 'episodes' / 'asset.txt'
        asset.unlink()
        try: asset.symlink_to(outside)
        except (OSError, NotImplementedError): pytest.skip('Symlinks unavailable')
        return files
    monkeypatch.setattr(storage_archive, '_source_files', swap)
    output = tmp_path / 'backup.zip'
    with pytest.raises(ValueError, match='symbolic link'):
        create_backup(source, output)
    assert not output.exists()


def test_backup_excludes_sqlite_runtime_sidecars(tmp_path):
    source = project(tmp_path / 'source')
    # The SQLite backup API includes committed database content; stale runtime
    # sidecars must not be replayed against the restored snapshot.
    (source / 'novelstudio.db-journal').write_bytes(b'stale journal')
    from backend.services.storage_archive import _source_files
    assert 'novelstudio.db-journal' not in [name for name, _ in _source_files(source)]


def test_restore_rejects_duplicate_archive_entries(tmp_path):
    archive = tmp_path / 'duplicate.zip'; make_archive(archive, {'novelstudio.db': b'db'})
    with pytest.warns(UserWarning, match='Duplicate name'):
        with zipfile.ZipFile(archive, 'a') as data: data.writestr('files/novelstudio.db', b'db')
    with pytest.raises(ValueError, match='duplicate'):
        restore_backup(archive, tmp_path / 'restored')
    assert not (tmp_path / 'restored').exists()


def test_backup_refuses_invalid_sqlite_without_publishing_archive(tmp_path):
    storage = tmp_path / 'source'; storage.mkdir()
    (storage / 'novelstudio.db').write_bytes(b'not a SQLite database')
    output = tmp_path / 'bad.zip'
    with pytest.raises(sqlite3.DatabaseError):
        create_backup(storage, output)
    assert not output.exists()


def test_restore_rejects_deeply_nested_manifest_before_creating_destination(tmp_path):
    archive = tmp_path / 'nested.zip'
    with zipfile.ZipFile(archive, 'w') as file:
        file.writestr('manifest.json', '[' * 2000 + '0' + ']' * 2000)
    with pytest.raises(ValueError, match='manifest'):
        restore_backup(archive, tmp_path / 'restore')
    assert not (tmp_path / 'restore').exists()


@pytest.mark.parametrize('sidecar', ['novelstudio.db-wal', 'novelstudio.db-shm', 'novelstudio.db-journal', '.worker.lock', '.novelstudio-restore-incomplete'])
def test_restore_rejects_runtime_sidecars_from_archive(tmp_path, sidecar):
    archive = tmp_path / 'sidecar.zip'
    make_archive(archive, {'novelstudio.db': b'db', sidecar: b'unsafe'})
    destination = tmp_path / 'restored'
    with pytest.raises(ValueError, match='unsafe path'):
        restore_backup(archive, destination)
    assert not destination.exists()


def test_restore_rejects_compressed_entries_before_creating_destination(tmp_path):
    archive = tmp_path / 'compressed.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as file:
        file.writestr('manifest.json', '{}')
    with pytest.raises(ValueError, match='unsupported compression'):
        restore_backup(archive, tmp_path / 'restored')
    assert not (tmp_path / 'restored').exists()


def test_backup_rejects_symlinked_sqlite_sidecar(tmp_path):
    source = project(tmp_path / 'source')
    target = tmp_path / 'other'; target.write_text('outside')
    try: (source / 'novelstudio.db-wal').symlink_to(target)
    except (OSError, NotImplementedError): pytest.skip('Symlinks unavailable')
    with pytest.raises(ValueError, match='runtime file'):
        create_backup(source, tmp_path / 'backup.zip')
    assert not (tmp_path / 'backup.zip').exists()


def test_backup_rejects_unrelated_sqlite_database(tmp_path):
    storage = tmp_path / 'source'; storage.mkdir()
    with sqlite3.connect(storage / 'novelstudio.db') as db:
        db.execute('CREATE TABLE unrelated (value TEXT)')
    output = tmp_path / 'bad.zip'
    with pytest.raises(ValueError, match='expected NovelStudio tables'):
        create_backup(storage, output)
    assert not output.exists()


def test_backup_does_not_overwrite_file_created_during_publication(tmp_path, monkeypatch):
    from backend.services import storage_archive
    source = project(tmp_path / 'source')
    destination = tmp_path / 'backup.zip'
    real_link = storage_archive.os.link
    def race(source_path, destination_path):
        destination.write_text('another process created this')
        return real_link(source_path, destination_path)
    monkeypatch.setattr(storage_archive.os, 'link', race)
    with pytest.raises(FileExistsError):
        create_backup(source, destination)
    assert destination.read_text() == 'another process created this'
    assert not list(tmp_path.glob('.novelstudio-backup-*'))


@pytest.mark.parametrize('unsafe', ['CON', 'aux.txt', 'dir/LPT¹.png', 'trailing.', 'space ', 'bad?.txt', 'a/../b', 'novelstudio.db-WAL'])
def test_restore_rejects_cross_platform_unsafe_names(tmp_path, unsafe):
    archive = tmp_path / 'unsafe.zip'
    make_archive(archive, {'novelstudio.db': b'db', unsafe: b'data'})
    with pytest.raises(ValueError, match='unsafe path'):
        restore_backup(archive, tmp_path / 'restored')
    assert not (tmp_path / 'restored').exists()


def test_restore_rejects_case_and_unicode_collisions_before_writing(tmp_path):
    for index, pair in enumerate([('asset.txt', 'ASSET.txt'), ('é.txt', 'e\u0301.txt')]):
        archive = tmp_path / f'collision-{index}.zip'
        make_archive(archive, {'novelstudio.db': b'db', pair[0]: b'a', pair[1]: b'b'})
        destination = tmp_path / f'restored-{index}'
        with pytest.raises(ValueError, match='conflict on other platforms'):
            restore_backup(archive, destination)
        assert not destination.exists()


def test_restore_rejects_file_directory_collision_before_writing(tmp_path):
    archive = tmp_path / 'collision.zip'
    make_archive(archive, {'novelstudio.db': b'db', 'folder': b'file', 'FOLDER/child.txt': b'child'})
    with pytest.raises(ValueError, match='File and directory names conflict'):
        restore_backup(archive, tmp_path / 'restored')
    assert not (tmp_path / 'restored').exists()


@pytest.mark.parametrize('unsafe', ['x' * 256, '/'.join(['x'] * 129), 'a' * 4097])
def test_restore_rejects_excessive_path_lengths(tmp_path, unsafe):
    archive = tmp_path / 'long.zip'
    make_archive(archive, {'novelstudio.db': b'db', unsafe: b'data'})
    with pytest.raises(ValueError, match='unsafe path'):
        restore_backup(archive, tmp_path / 'restored')
    assert not (tmp_path / 'restored').exists()


def test_backup_does_not_silently_skip_case_variant_of_runtime_file(tmp_path):
    source = project(tmp_path / 'source')
    (source / 'NOVELSTUDIO.DB-WAL').write_text('user data')
    with pytest.raises(ValueError, match='conflicts with a runtime sidecar'):
        create_backup(source, tmp_path / 'backup.zip')
    assert (source / 'NOVELSTUDIO.DB-WAL').read_text() == 'user data'
    assert not (tmp_path / 'backup.zip').exists()


def test_incomplete_restore_cannot_be_backed_up_or_opened(tmp_path):
    import os
    import subprocess
    import sys
    source = project(tmp_path / 'source')
    (source / '.novelstudio-restore-incomplete').write_text('incomplete')
    with pytest.raises(ValueError, match='incomplete restore'):
        create_backup(source, tmp_path / 'backup.zip')
    env = {**os.environ, 'NOVELSTUDIO_STORAGE': str(source)}
    env.pop('DATABASE_URL', None)
    result = subprocess.run([sys.executable, '-c', 'import backend.database.db'], env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert 'incomplete restore' in result.stderr
    assert not (tmp_path / 'backup.zip').exists()


def test_restore_marker_creation_failure_does_not_leave_empty_destination(tmp_path, monkeypatch):
    from pathlib import Path
    source = project(tmp_path / 'source'); archive = tmp_path / 'backup.zip'
    create_backup(source, archive)
    target = tmp_path / 'restored'; original_open = Path.open
    def fail_marker(path, *args, **kwargs):
        if path.name == '.novelstudio-restore-incomplete': raise OSError('disk unavailable')
        return original_open(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', fail_marker)
    with pytest.raises(OSError, match='disk unavailable'):
        restore_backup(archive, target)
    assert not target.exists()


def test_backup_rejects_junction_like_directory(tmp_path, monkeypatch):
    from backend.services import storage_archive
    source = project(tmp_path / 'source')
    original = storage_archive._is_link_or_junction
    monkeypatch.setattr(storage_archive, '_is_link_or_junction', lambda path: path.name == 'episodes' or original(path))
    with pytest.raises(ValueError, match='junction directory'):
        create_backup(source, tmp_path / 'backup.zip')
    assert not (tmp_path / 'backup.zip').exists()


def test_restore_marks_an_unrelated_sqlite_database_incomplete(tmp_path):
    unrelated = tmp_path / 'other.db'
    with sqlite3.connect(unrelated) as db:
        db.execute('CREATE TABLE unrelated (value TEXT)')
    db.close()
    archive = tmp_path / 'unrelated.zip'
    make_archive(archive, {'novelstudio.db': unrelated.read_bytes()})
    destination = tmp_path / 'restored'
    with pytest.raises(ValueError, match='expected NovelStudio tables'):
        restore_backup(archive, destination)
    assert (destination / '.novelstudio-restore-incomplete').is_file()


def test_restored_synthetic_project_remains_readable_through_application_models(tmp_path):
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session as OrmSession
    from backend.database.db import Base
    from backend.models import Novel, Chapter, StoryFact, ImageAsset
    from backend.agents.director.director import analyze
    from backend.schemas import Plan

    source = tmp_path / 'source'; source.mkdir()
    engine = create_engine(f'sqlite:///{source / "novelstudio.db"}')
    Base.metadata.create_all(engine)
    with OrmSession(engine) as db:
        novel = Novel(title='Synthetic Lantern'); db.add(novel); db.flush()
        plan = analyze(1, 'Mira found a lantern.', 'fantasy')
        chapter = Chapter(novel_id=novel.id, number=1, title='Opening', text='Mira found a lantern.',
                          plan=plan.model_dump_json(), plan_revision=1, status='review')
        fact = StoryFact(novel_id=novel.id, category='object', subject='Lantern',
                         content='A silver lantern', start_chapter=1)
        asset = ImageAsset(novel_id=novel.id, name='Synthetic asset', path='novels/1/images/asset.bin')
        db.add_all([chapter, fact, asset]); db.commit()
    engine.dispose()
    asset_path = source / 'novels' / '1' / 'images' / 'asset.bin'
    asset_path.parent.mkdir(parents=True); asset_path.write_bytes(b'synthetic fixture, not an image')
    archive = tmp_path / 'backup.zip'; destination = tmp_path / 'restored'
    create_backup(source, archive); restore_backup(archive, destination)
    restored_engine = create_engine(f'sqlite:///{destination / "novelstudio.db"}')
    try:
        with OrmSession(restored_engine) as db:
            assert db.scalar(select(Novel)).title == 'Synthetic Lantern'
            chapter = db.scalar(select(Chapter)); assert chapter.text == 'Mira found a lantern.'
            assert Plan.model_validate_json(chapter.plan).scenes[0].chapter_id == chapter.id
            assert db.scalar(select(StoryFact)).content == 'A silver lantern'
            restored_asset = db.scalar(select(ImageAsset))
            assert (destination / restored_asset.path).read_bytes() == b'synthetic fixture, not an image'
    finally:
        restored_engine.dispose()


def test_restored_legacy_database_upgrades_without_changing_source(tmp_path):
    import os
    import subprocess
    import sys
    root = __import__('pathlib').Path(__file__).resolve().parents[2]
    source = tmp_path / 'source'; source.mkdir()
    source_db = source / 'novelstudio.db'
    env = {**os.environ, 'NOVELSTUDIO_STORAGE': str(source), 'DATABASE_URL': f'sqlite:///{source_db}'}
    command = [sys.executable, '-m', 'alembic', '-c', 'backend/alembic.ini']
    subprocess.run(command + ['upgrade', '0001'], cwd=root, env=env, check=True, capture_output=True, text=True)
    with sqlite3.connect(source_db) as db:
        db.execute("INSERT INTO novels VALUES (1, 'Synthetic legacy', 'fantasy', '2024-01-01')")
        db.execute("INSERT INTO chapters VALUES (1, 1, 1, 'First', 'Preserved text', NULL, 'imported')")
    db.close()
    (source / 'asset.txt').write_text('synthetic asset')
    archive = tmp_path / 'backup.zip'; restored = tmp_path / 'restored'
    create_backup(source, archive); restore_backup(archive, restored)
    restored_db = restored / 'novelstudio.db'
    restored_env = {**env, 'NOVELSTUDIO_STORAGE': str(restored), 'DATABASE_URL': f'sqlite:///{restored_db}'}
    subprocess.run(command + ['upgrade', 'head'], cwd=root, env=restored_env, check=True, capture_output=True, text=True)
    with sqlite3.connect(restored_db) as db:
        assert db.execute('SELECT text FROM chapters WHERE id=1').fetchone() == ('Preserved text',)
        assert db.execute('SELECT version_num FROM alembic_version').fetchone() == ('0088',)
        assert db.execute('SELECT count(*) FROM voice_clone_attempts').fetchone() == (0,)
    with sqlite3.connect(source_db) as db:
        assert db.execute('SELECT version_num FROM alembic_version').fetchone() == ('0001',)
    assert (restored / 'asset.txt').read_text() == 'synthetic asset'
