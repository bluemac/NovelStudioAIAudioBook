"""Exercise the upgrade path against a populated legacy database."""
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import pytest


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
    upgrade('0033')
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO usage_reservations (id,job_id,provider,category,amount_micros,status,created_at) VALUES (1,1,'runpod','image',5000,'reserved','2024-01-01')")
        db.execute("INSERT INTO remote_image_requests (id,job_id,cache_key,reservation_id,remote_id,created_at) VALUES (1,1,?,1,NULL,'2024-01-01')",('a'*64,))
    upgrade('head')
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT legacy_reservation_id,status,confirmed_micros FROM provider_attempts').fetchone()==(1,'uncertain',None)
        assert db.execute('SELECT text, plan, plan_revision FROM chapters WHERE id = 1').fetchone() == ('Original text', plan, 0)
        assert db.execute('SELECT version, plan_json FROM plan_revisions WHERE chapter_id = 1').fetchone() == (0, plan)
        assert db.execute('SELECT status, output, ducking_ratio FROM jobs WHERE id = 1').fetchone() == ('completed', 'episodes/1/episode.mp4', 8.0)
        assert db.execute('SELECT voice_overrides_snapshot FROM jobs WHERE id = 1').fetchone() == (None,)
        assert db.execute('SELECT image_hashes_snapshot FROM jobs WHERE id = 1').fetchone() == (None,)
        assert db.execute('SELECT audio_hashes_snapshot FROM jobs WHERE id = 1').fetchone() == (None,)
        assert db.execute('SELECT version_num FROM alembic_version').fetchone() == ('0085',)
        assert db.execute('SELECT count(*) FROM voice_clone_attempts').fetchone() == (0,)


def test_existing_character_profile_gets_revision_without_losing_data(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'profile.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0051'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Novel','fantasy','2024-01-01')")
        db.execute("INSERT INTO characters (id,novel_id,name,description,voice_id) VALUES (1,1,'Mira','','en-us')")
        db.execute("INSERT INTO character_profiles (character_id,profile_json) VALUES (1,?)", ('{"appearance":"scar"}',))
        db.execute("INSERT INTO story_facts (id,novel_id,category,subject,content,start_chapter,created_at) VALUES (1,1,'event','Mira','A fact',1,'2024-01-01')")
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT profile_json,revision FROM character_profiles WHERE character_id=1').fetchone()==('{"appearance":"scar"}',0)
        assert db.execute('SELECT name,voice_id,description,revision FROM characters WHERE id=1').fetchone()==('Mira','en-us','',0)
        assert db.execute('SELECT content,revision FROM story_facts WHERE id=1').fetchone()==('A fact',0)


def test_fact_identity_migration_preserves_links_and_prevents_future_id_reuse(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'fact-identity.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0056'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Novel','fantasy','2024-01-01')")
        db.execute("INSERT INTO story_facts (id,novel_id,category,subject,content,start_chapter,created_at) VALUES (1,1,'event','Tower','Fell',1,'2024-01-01')")
        db.execute("INSERT INTO story_entities (id,novel_id,category,name,normalized_name,known_from) VALUES (1,1,'location','Tower','tower',1)")
        db.execute('INSERT INTO story_fact_entities (fact_id,entity_id) VALUES (1,1)')
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT content,revision FROM story_facts WHERE id=1').fetchone()==('Fell',0)
        assert db.execute('SELECT fact_id,entity_id FROM story_fact_entities').fetchone()==(1,1)
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert any(row[1]=='ix_story_facts_novel_chapter' for row in db.execute('PRAGMA index_list(story_facts)'))
    subprocess.run(command+['downgrade','0056'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT content FROM story_facts WHERE id=1').fetchone()==('Fell',)
        assert db.execute('SELECT fact_id,entity_id FROM story_fact_entities').fetchone()==(1,1)
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute('DELETE FROM story_fact_entities WHERE fact_id=1')
        db.execute('DELETE FROM story_facts WHERE id=1')
        db.execute("INSERT INTO story_facts (novel_id,category,subject,content,start_chapter,created_at) VALUES (1,'event','Tower','Rebuilt',1,'2024-01-02')")
        assert db.execute('SELECT id FROM story_facts').fetchone()[0]>1


def test_character_item_identity_migration_preserves_data_and_references(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'character-items.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0057'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Novel','fantasy','2024-01-01')")
        db.execute("INSERT INTO characters (id,novel_id,name,description,voice_id) VALUES (1,1,'Mira','','en-us')")
        db.execute("INSERT INTO character_aliases (id,novel_id,character_id,name,normalized) VALUES (1,1,1,'Wanderer','wanderer')")
        db.execute("INSERT INTO image_assets (id,novel_id,name,path,created_at) VALUES (1,1,'Portrait','portrait.png','2024-01-01')")
        db.execute("INSERT INTO character_reference_items (id,character_id,image_asset_id,label,approved,created_at) VALUES (1,1,1,'Portrait',1,'2024-01-01')")
        db.execute("INSERT INTO reference_generation_jobs (id,character_id,status,prompt,image_config,reference_id,created_at) VALUES (1,1,'completed','prompt','{}',1,'2024-01-01')")
        db.executemany("INSERT INTO story_facts (id,novel_id,category,subject,content,start_chapter,created_at) VALUES (?,1,'event','Tower',?,1,'2024-01-01')",[(1,'Fell'),(2,'Stood')])
        db.execute("INSERT INTO overlap_decisions (id,novel_id,first_id,second_id,signature,decision,created_at) VALUES (1,1,1,2,'signature','retain_both','2024-01-01')")
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT name,revision FROM character_aliases WHERE id=1').fetchone()==('Wanderer',0)
        assert db.execute('SELECT label,revision FROM character_reference_items WHERE id=1').fetchone()==('Portrait',0)
        assert db.execute('SELECT reference_id FROM reference_generation_jobs WHERE id=1').fetchone()==(1,)
        assert db.execute('SELECT first_id,second_id FROM overlap_decisions WHERE id=1').fetchone()==(1,2)
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        db.execute('DELETE FROM character_aliases WHERE id=1')
        db.execute("INSERT INTO character_aliases (novel_id,character_id,name,normalized) VALUES (1,1,'Wanderer','wanderer')")
        db.execute('UPDATE reference_generation_jobs SET reference_id=NULL WHERE id=1')
        db.execute('DELETE FROM character_reference_items WHERE id=1')
        db.execute("INSERT INTO character_reference_items (character_id,image_asset_id,label,approved,created_at) VALUES (1,1,'Portrait',1,'2024-01-02')")
        db.execute('DELETE FROM overlap_decisions WHERE id=1')
        db.execute("INSERT INTO overlap_decisions (novel_id,first_id,second_id,signature,decision,created_at) VALUES (1,1,2,'signature','retain_both','2024-01-02')")
        assert db.execute('SELECT id FROM character_aliases').fetchone()[0]>1
        assert db.execute('SELECT id FROM character_reference_items').fetchone()[0]>1
        assert db.execute('SELECT id FROM overlap_decisions').fetchone()[0]>1


def test_proposal_revision_migration_preserves_existing_review(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'proposal-revision.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0058'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Novel','fantasy','2024-01-01')")
        db.execute("INSERT INTO chapters (id,novel_id,number,title,text,status) VALUES (1,1,1,'One','A tower fell.','imported')")
        db.execute("INSERT INTO continuity_proposals (id,chapter_id,fingerprint,data_json,status,created_at) VALUES (1,1,'hash','{}','rejected','2024-01-01')")
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT status,data_json,revision FROM continuity_proposals WHERE id=1').fetchone()==('rejected','{}',0)


def test_fact_link_identity_migration_preserves_existing_link(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'link-identity.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0059'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Novel','fantasy','2024-01-01')")
        db.execute("INSERT INTO story_facts (id,novel_id,category,subject,content,start_chapter,created_at) VALUES (1,1,'event','Tower','Fell',1,'2024-01-01')")
        db.execute("INSERT INTO story_entities (id,novel_id,category,name,normalized_name,known_from) VALUES (1,1,'location','Tower','tower',1)")
        db.execute('INSERT INTO story_fact_entities (id,fact_id,entity_id) VALUES (1,1,1)')
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT id,fact_id,entity_id FROM story_fact_entities').fetchone()==(1,1,1)
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        db.execute('DELETE FROM story_fact_entities WHERE id=1')
        db.execute('INSERT INTO story_fact_entities (fact_id,entity_id) VALUES (1,1)')
        assert db.execute('SELECT id FROM story_fact_entities').fetchone()[0]>1


def test_fact_normalization_migration_preserves_original_text(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'fact-normalization.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0060'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Novel','fantasy','2024-01-01')")
        db.execute("INSERT INTO story_facts (id,novel_id,category,subject,content,start_chapter,created_at) VALUES (1,1,'appearance',?,?,1,'2024-01-01')",('E\u0301LARA','Silver   CLOAK'))
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT subject,content,normalized_subject,normalized_content FROM story_facts WHERE id=1').fetchone()==('E\u0301LARA','Silver   CLOAK','élara','silver cloak')
        assert any(row[1]=='ix_story_facts_normalized_subject' for row in db.execute('PRAGMA index_list(story_facts)'))
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    subprocess.run(command+['downgrade','0060'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT subject,content FROM story_facts WHERE id=1').fetchone()==('E\u0301LARA','Silver   CLOAK')
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT normalized_subject,normalized_content FROM story_facts WHERE id=1').fetchone()==('élara','silver cloak')


def test_existing_alias_survives_chapter_scope_migration(tmp_path):
    root=Path(__file__).resolve().parents[2]; db_path=tmp_path/'alias.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0032'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Novel','fantasy','2024-01-01')")
        db.execute("INSERT INTO characters (id,novel_id,name,description,voice_id) VALUES (1,1,'Mira','','en-us')")
        db.execute("INSERT INTO character_aliases (id,novel_id,character_id,name,normalized) VALUES (1,1,1,'Wanderer','wanderer')")
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT name,normalized,known_from,revision FROM character_aliases WHERE id=1').fetchone()==('Wanderer','wanderer',None,0)
        assert db.execute('SELECT voice_provider FROM characters WHERE id=1').fetchone()==(None,)


def test_sound_licensing_migration_preserves_existing_records(tmp_path):
    root = Path(__file__).resolve().parents[2]
    db_path = tmp_path / 'sound-legacy.db'
    env = {**os.environ, 'NOVELSTUDIO_STORAGE': str(tmp_path), 'DATABASE_URL': f'sqlite:///{db_path}'}
    command = [sys.executable, '-m', 'alembic', '-c', 'backend/alembic.ini']
    subprocess.run(command + ['upgrade', '0039'], cwd=root, env=env, check=True, capture_output=True, text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at,music_path) VALUES (1,'Novel','fantasy','2024-01-01','track.wav')")
        db.execute("INSERT INTO sound_assets (id,novel_id,name,path,created_at) VALUES (1,1,'Rain','rain.wav','2024-01-01')")
    subprocess.run(command + ['upgrade', 'head'], cwd=root, env=env, check=True, capture_output=True, text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT name,path,creator,license_description FROM sound_assets').fetchone() == ('Rain','rain.wav','','')
        assert db.execute('SELECT music_path,music_metadata FROM novels WHERE id=1').fetchone() == ('track.wav','{}')


def test_reference_finalizing_migration_rejects_conflicts_without_discarding_jobs(tmp_path):
    root=Path(__file__).resolve().parents[2]; db_path=tmp_path/'references.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0046'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Novel','fantasy','2024-01-01')")
        db.execute("INSERT INTO characters (id,novel_id,name,description,voice_id) VALUES (1,1,'Mira','','en-us')")
        db.execute("INSERT INTO image_assets (id,novel_id,name,path,created_at) VALUES (1,1,'Portrait','portrait.png','2024-01-01')")
        db.execute("INSERT INTO character_reference_items (id,character_id,image_asset_id,label,approved,created_at) VALUES (1,1,1,'Original',1,'2024-01-01')")
        db.executemany("INSERT INTO reference_generation_jobs (id,character_id,status,prompt,image_config,created_at) VALUES (?,1,?,'prompt','{}','2024-01-01')",[(1,'finalizing'),(2,'queued')])
    result=subprocess.run(command+['upgrade','head'],cwd=root,env=env,capture_output=True,text=True)
    assert result.returncode != 0 and 'resolve overlapping active jobs' in result.stderr
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT id,status FROM reference_generation_jobs ORDER BY id').fetchall()==[(1,'finalizing'),(2,'queued')]
        assert db.execute('SELECT version_num FROM alembic_version').fetchone()==('0046',)
        db.execute("UPDATE reference_generation_jobs SET status='failed' WHERE id=2")
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT label,approved,revision FROM character_reference_items WHERE id=1').fetchone()==('Original',1,0)
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO reference_generation_jobs (id,character_id,status,prompt,image_config,created_at) VALUES (3,1,'queued','prompt','{}','2024-01-01')")


def test_settings_revision_migration_preserves_existing_settings(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'settings.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0054'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO provider_preferences (id,director,local_config) VALUES (1,'mock','{}')")
        db.execute("INSERT INTO planning_rates (id,rates_json) VALUES (1,?)", ('{"image_per_image":"0.5"}',))
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT director,revision FROM provider_preferences').fetchone()==('mock',0)
        assert db.execute('SELECT rates_json,revision FROM planning_rates').fetchone()==('{"image_per_image":"0.5"}',0)


def test_overlap_review_revision_migration_preserves_decisions(tmp_path):
    root = Path(__file__).resolve().parents[2]
    db_path = tmp_path / 'review-revision.db'
    env = {**os.environ, 'NOVELSTUDIO_STORAGE': str(tmp_path), 'DATABASE_URL': f'sqlite:///{db_path}'}
    command = [sys.executable, '-m', 'alembic', '-c', 'backend/alembic.ini']
    subprocess.run(command + ['upgrade', '0061'], cwd=root, env=env, check=True, capture_output=True, text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Novel','fantasy','2024-01-01')")
        for fact_id in (1, 2):
            db.execute("INSERT INTO story_facts (id,novel_id,category,subject,content,start_chapter,created_at) VALUES (?,1,'appearance','Mira',?,1,'2024-01-01')", (fact_id, str(fact_id)))
        db.execute("INSERT INTO overlap_decisions (id,novel_id,first_id,second_id,signature,decision,created_at) VALUES (1,1,1,2,?,'dismiss','2024-01-01')", ('a' * 64,))
    subprocess.run(command + ['upgrade', 'head'], cwd=root, env=env, check=True, capture_output=True, text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT decision,revision FROM overlap_decisions').fetchone() == ('dismiss', 0)
    subprocess.run(command + ['downgrade', '0061'], cwd=root, env=env, check=True, capture_output=True, text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT decision FROM overlap_decisions').fetchone() == ('dismiss',)
        assert 'AUTOINCREMENT' in db.execute("SELECT sql FROM sqlite_master WHERE name='overlap_decisions'").fetchone()[0].upper()
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    subprocess.run(command + ['upgrade', 'head'], cwd=root, env=env, check=True, capture_output=True, text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT decision,revision FROM overlap_decisions').fetchone() == ('dismiss', 0)


def test_creation_receipt_migration_preserves_projects(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'creation-receipts.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0062'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Kept','fantasy','2024-01-01')")
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO creation_receipts (token,scope,fingerprint,resource_ids,created_at) VALUES (?,?,?,?,?)",('00000000-0000-4000-8000-000000000001','novel','a'*64,'[1]','2024-01-01'))
        assert db.execute('SELECT title FROM novels').fetchone()==('Kept',)
    subprocess.run(command+['downgrade','0062'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT title FROM novels').fetchone()==('Kept',)
        assert db.execute("SELECT name FROM sqlite_master WHERE name='creation_receipts'").fetchone() is None
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT count(*) FROM creation_receipts').fetchone()==(0,)
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]


def test_existing_unmarked_receipt_is_not_bound_to_reused_record(tmp_path):
    from fastapi import HTTPException
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session as DbSession
    from backend.models import CreationReceipt
    from backend.services.creation_receipts import receipt_resources
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'unmarked-receipt.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0063'],cwd=root,env=env,check=True,capture_output=True,text=True)
    token='00000000-0000-4000-8000-000000000004'
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Existing','fantasy','2024-01-01')")
        db.execute("INSERT INTO creation_receipts (token,scope,fingerprint,resource_ids,created_at) VALUES (?,?,?,?,?)",(token,'novel','a'*64,'[1]','2024-01-01'))
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    engine=create_engine(f'sqlite:///{db_path}')
    try:
        with DbSession(engine) as db:
            with pytest.raises(HTTPException) as error:
                receipt_resources(db,db.get(CreationReceipt,token))
            assert error.value.status_code==410
    finally: engine.dispose()
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT title,creation_marker FROM novels WHERE id=1').fetchone()==('Existing',None)
        assert db.execute('SELECT token FROM creation_receipts').fetchone()==(token,)
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]


def test_reference_job_marker_migration_preserves_existing_job(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'reference-marker.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0064'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Novel','fantasy','2024-01-01')")
        db.execute("INSERT INTO characters (id,novel_id,name,description,voice_id) VALUES (1,1,'Mira','','en-us')")
        db.execute("INSERT INTO reference_generation_jobs (id,character_id,status,prompt,image_config,created_at) VALUES (1,1,'completed','prompt','{}','2024-01-01')")
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT status,creation_marker FROM reference_generation_jobs WHERE id=1').fetchone()==('completed',None)
    subprocess.run(command+['downgrade','0064'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT status FROM reference_generation_jobs WHERE id=1').fetchone()==('completed',)
        index_sql=db.execute("SELECT sql FROM sqlite_master WHERE name='uq_active_reference_generation'").fetchone()
        assert index_sql and 'WHERE' in index_sql[0].upper()
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]


def test_reference_retry_marker_migration_preserves_jobs_and_unique_index(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'reference-retry-marker.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0065'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels (id,title,style,created_at) VALUES (1,'Novel','fantasy','2024-01-01')")
        db.execute("INSERT INTO characters (id,novel_id,name,description,voice_id) VALUES (1,1,'Mira','','en-us')")
        db.execute("INSERT INTO reference_generation_jobs (id,character_id,status,prompt,image_config,created_at) VALUES (1,1,'failed','prompt','{}','2024-01-01')")
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT status,retry_marker FROM reference_generation_jobs').fetchone()==('failed',None)
    subprocess.run(command+['downgrade','0065'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT status FROM reference_generation_jobs').fetchone()==('failed',)
        index=db.execute("SELECT sql FROM sqlite_master WHERE name='uq_active_reference_generation'").fetchone()
        assert index and 'WHERE' in index[0].upper()
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]


def test_recurring_creation_marker_migration_preserves_series(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'recurring-marker.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0001'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels VALUES (1, 'Novel', 'fantasy', '2024-01-01')")
        db.execute("INSERT INTO chapters VALUES (1, 1, 1, 'First', 'Text', NULL, 'analyzed')")
        db.execute("INSERT INTO jobs VALUES (1, 1, 'scheduled', 'scheduled', 0, NULL, 0, NULL, '2024-01-01', '2024-01-01')")
    subprocess.run(command+['upgrade','0066'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO recurring_series (id,template_job_id,interval_hours,max_occurrences,status,created_at) VALUES (1,1,24,3,'active','2024-01-01')")
        db.execute("INSERT INTO recurring_occurrences (id,series_id,job_id,number) VALUES (1,1,1,1)")
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT status,creation_marker FROM recurring_series').fetchone()==('active',None)
        assert db.execute('SELECT revision FROM recurring_series').fetchone()==(1,)
    subprocess.run(command+['downgrade','0066'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT status FROM recurring_series').fetchone()==('active',)
        assert db.execute('SELECT series_id,job_id FROM recurring_occurrences').fetchone()==(1,1)
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]


def test_episode_retry_marker_migration_preserves_jobs_and_active_index(tmp_path):
    root=Path(__file__).resolve().parents[2];db_path=tmp_path/'episode-retry.db'
    env={**os.environ,'NOVELSTUDIO_STORAGE':str(tmp_path),'DATABASE_URL':f'sqlite:///{db_path}'}
    command=[sys.executable,'-m','alembic','-c','backend/alembic.ini']
    subprocess.run(command+['upgrade','0001'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO novels VALUES (1, 'Novel', 'fantasy', '2024-01-01')")
        db.execute("INSERT INTO chapters VALUES (1, 1, 1, 'First', 'Text', NULL, 'analyzed')")
        db.execute("INSERT INTO jobs VALUES (1, 1, 'failed', 'failed', 0, NULL, 0, NULL, '2024-01-01', '2024-01-01')")
    subprocess.run(command+['upgrade','head'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT status,retry_marker FROM jobs').fetchone()==('failed',None)
    subprocess.run(command+['downgrade','0068'],cwd=root,env=env,check=True,capture_output=True,text=True)
    with sqlite3.connect(db_path) as db:
        assert db.execute('SELECT status FROM jobs').fetchone()==('failed',)
        index=db.execute("SELECT sql FROM sqlite_master WHERE name='uq_active_job_chapter'").fetchone()
        assert index and 'WHERE' in index[0].upper()
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
