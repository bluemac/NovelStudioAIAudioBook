"""Exercise the upgrade path against a populated legacy database."""
import os
from pathlib import Path
import sqlite3
import subprocess
import sys


def test_legacy_database_upgrades_preserving_chapter_and_job(tmp_path):
    root = Path(__file__).resolve().parents[2]
    db_path = tmp_path / 'legacy.db'
    env = {**os.environ, 'NOVELSTUDIO_STORAGE': str(tmp_path), 'DATABASE_URL': f'sqlite:///{db_path}'}
    command = [sys.executable, '-m', 'alembic', '-c', 'backend/alembic.ini']
    def upgrade(revision):
        subprocess.run(command + ['upgrade', revision], cwd=root, env=env, check=True, capture_output=True, text=True)
    upgrade('0001')
    plan = '{"scenes": []}'
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels VALUES (1, 'Legacy novel', 'fantasy', '2024-01-01')")
        db.execute("INSERT INTO chapters VALUES (1, 1, 1, 'First', 'Original text', ?, 'analyzed')", (plan,))
        db.execute("INSERT INTO jobs VALUES (1, 1, 'completed', 'done', 100, NULL, 0, 'episodes/1/episode.mp4', '2024-01-01', '2024-01-01')")
    upgrade('head')
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT text, plan, plan_revision FROM chapters WHERE id = 1').fetchone() == ('Original text', plan, 0)
        assert db.execute('SELECT version, plan_json FROM plan_revisions WHERE chapter_id = 1').fetchone() == (0, plan)
        assert db.execute('SELECT status, output, ducking_ratio FROM jobs WHERE id = 1').fetchone() == ('completed', 'episodes/1/episode.mp4', 8.0)
        assert db.execute('SELECT version_num FROM alembic_version').fetchone() == ('0027',)
