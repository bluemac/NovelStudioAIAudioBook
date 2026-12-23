from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.models import Base, Chapter, ImageAsset, Job, Novel, SoundAsset
from backend.services.storage_presence import inspect_references


@pytest.fixture
def presence_database(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "test.db"}')
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine)
    root = tmp_path / 'storage'
    root.mkdir()
    (root / 'present').write_bytes(b'synthetic, not media')
    (tmp_path / 'outside').write_bytes(b'outside')
    with sessions() as db:
        novel = Novel(title='Example', music_path='present')
        db.add(novel)
        db.flush()
        chapter = Chapter(novel_id=novel.id, number=1, title='Chapter', text='Text')
        db.add(chapter)
        db.flush()
        db.add_all([
            ImageAsset(novel_id=novel.id, name='Here', path='present'),
            ImageAsset(novel_id=novel.id, name='Gone', path='missing'),
            ImageAsset(novel_id=novel.id, name='Traversal', path='../outside'),
            SoundAsset(novel_id=novel.id, name='Sound', path='missing-sound'),
            Job(chapter_id=chapter.id, status='completed', output='present'),
        ])
        db.commit()
    yield sessions, root
    engine.dispose()


def test_presence_only_checks_referenced_primary_files(presence_database):
    sessions, root = presence_database
    with sessions() as db:
        result = inspect_references(db, root)
    assert result['checked'] == 6
    assert result['unavailable'] == 3
    assert [item['label'] for item in result['issues']] == ['Gone', 'Traversal', 'Sound']
    assert not result['truncated'] and not result['issues_truncated']
    assert 'playback' in result['note'] and 'not checked' in result['note']


def test_bounded_results_and_symlink_are_reported(presence_database, tmp_path):
    sessions, root = presence_database
    try:
        (root / 'link').symlink_to(tmp_path / 'outside')
    except (OSError, NotImplementedError):
        pytest.skip('Symlink creation unavailable')
    with sessions() as db:
        novel_id = db.query(Novel.id).first()[0]
        db.add(ImageAsset(novel_id=novel_id, name='Link', path='link'))
        db.commit()
        full = inspect_references(db, root, max_issues=1)
        bounded = inspect_references(db, root, max_checks=2)
    assert full['unavailable'] == 4
    assert full['issues_truncated'] and len(full['issues']) == 1
    assert bounded['checked'] == 2 and bounded['truncated']


def test_presence_api_uses_database_and_configured_storage(client, presence_database, monkeypatch):
    from backend.api import main
    sessions, root = presence_database
    monkeypatch.setattr(main, 'Session', sessions)
    monkeypatch.setattr(main, 'ROOT', root)
    response = client.get('/api/storage/presence')
    assert response.status_code == 200
    assert response.json()['checked'] == 6
    assert response.json()['unavailable'] == 3
