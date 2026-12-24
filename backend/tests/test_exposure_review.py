"""Manual review changes application exposure, never provider-confirmed charges."""
from datetime import datetime,timedelta,timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.database.db import Base
from backend.models import Novel,Chapter,Character,Job,ProviderAttempt,UsageReservation,PaidVoicePreviewAttempt,PaidDirectorAttempt
from backend.services.costing.budget import monthly_reserved,month_start


@pytest.fixture
def ledger(client,monkeypatch,tmp_path):
    from backend.api import main
    from backend.services.costing import budget
    engine=create_engine(f'sqlite:///{tmp_path}/review.db',connect_args={'check_same_thread':False});Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,expire_on_commit=False);monkeypatch.setattr(main,'Session',factory);monkeypatch.setattr(budget,'Session',factory)
    old=month_start()-timedelta(days=1)
    with factory() as db:
        novel=Novel(title='Review');db.add(novel);db.flush()
        chapter=Chapter(novel_id=novel.id,number=1,title='One',text='Story');db.add(chapter);db.flush()
        character=Character(novel_id=novel.id,name='Mira',voice_id='en-us',description='');db.add(character);db.flush()
        job=Job(chapter_id=chapter.id,status='running');db.add(job);db.flush()
        linked=UsageReservation(job_id=job.id,provider='runpod',category='image',amount_micros=10000,created_at=old);db.add(linked);db.flush()
        attempt=ProviderAttempt(job_id=job.id,legacy_reservation_id=linked.id,provider='runpod',category='image',item_key='item',request_hash='a'*64,estimate_micros=10000,reserved_micros=10000,status='uncertain',created_at=old,updated_at=old);db.add(attempt)
        legacy=UsageReservation(job_id=job.id,provider='openai',category='image',amount_micros=20000,created_at=old);db.add(legacy)
        preview=PaidVoicePreviewAttempt(token=str(uuid4()),character_id=character.id,estimate_token='b'*64,estimate_micros=30000,status='uncertain',created_at=old);db.add(preview)
        director=PaidDirectorAttempt(token=str(uuid4()),chapter_id=chapter.id,estimate_token='c'*64,estimate_micros=40000,plan_revision=0,status='intent',created_at=datetime.now(timezone.utc).replace(tzinfo=None));db.add(director)
        db.commit();return factory,job.id,attempt.id,linked.id,legacy.id,preview.token,director.token


def test_review_old_exposure_does_not_claim_actual_charge(client,ledger):
    factory,job_id,attempt,linked,legacy,preview,director=ledger
    with factory() as db: assert monthly_reserved(db)==100000
    path=f'/api/usage/exposure/attempt/{attempt}/review'
    assert client.post(path,json={'checked_provider':False}).status_code==422
    assert client.post(path,json={'checked_provider':True}).status_code==409
    assert client.post(f'/api/usage/exposure/reservation/{linked}/review',json={'checked_provider':True}).status_code==409
    with factory() as db: db.get(Job,job_id).status='failed';db.commit()
    reviewed=client.post(path,json={'checked_provider':True});assert reviewed.status_code==200 and reviewed.json()['confirmed_charge'] is False
    assert client.post(f'/api/usage/exposure/reservation/{legacy}/review',json={'checked_provider':True}).status_code==200
    assert client.post(f'/api/usage/exposure/voice_preview/{preview}/review',json={'checked_provider':True}).status_code==200
    assert client.post(f'/api/usage/exposure/director/{director}/review',json={'checked_provider':True}).status_code==409
    with factory() as db:
        assert monthly_reserved(db)==40000
        assert db.get(ProviderAttempt,attempt).confirmed_micros is None
        db.get(PaidDirectorAttempt,director).created_at=month_start()-timedelta(days=1);db.commit()
    assert client.post(f'/api/usage/exposure/director/{director}/review',json={'checked_provider':True}).status_code==200
    with factory() as db: assert monthly_reserved(db)==0
    usage=client.get('/api/usage').json()
    assert usage['confirmed_actual_micros'] is None and usage['monthly_unknown_charge_count']>0
    assert usage['attempts'][0]['reviewed_at'] is not None
    assert next(row for row in usage['reservations'] if row['id']==linked)['linked_attempt_id']==attempt


def test_current_month_remains_reserved_even_after_review(client,ledger):
    factory,job_id,attempt,linked,legacy,preview,director=ledger
    with factory() as db:
        db.get(Job,job_id).status='failed';db.get(PaidVoicePreviewAttempt,preview).created_at=datetime.now(timezone.utc).replace(tzinfo=None);db.commit()
    assert client.post(f'/api/usage/exposure/voice_preview/{preview}/review',json={'checked_provider':True}).status_code==200
    with factory() as db: assert monthly_reserved(db)>=30000


def test_new_provider_response_clears_review_and_restores_exposure(client,ledger):
    from backend.services.costing import budget
    factory,job_id,attempt,linked,legacy,preview,director=ledger
    with factory() as db: db.get(Job,job_id).status='failed';db.commit()
    assert client.post(f'/api/usage/exposure/attempt/{attempt}/review',json={'checked_provider':True}).status_code==200
    with factory() as db: assert db.get(ProviderAttempt,attempt).reviewed_at is not None
    budget.record_provider_usage(linked,{'input_tokens':1})
    with factory() as db:
        assert db.get(ProviderAttempt,attempt).reviewed_at is None
        assert monthly_reserved(db)==100000


def test_old_unreviewed_exposure_is_not_permanently_hidden(client,ledger):
    factory,job_id,attempt,linked,legacy,preview,director=ledger
    with factory() as db:
        first=db.get(PaidDirectorAttempt,director);chapter_id=first.chapter_id;db.delete(first)
        tokens=[str(uuid4()) for _ in range(101)]
        for index,token in enumerate(tokens):
            db.add(PaidDirectorAttempt(token=token,chapter_id=chapter_id,estimate_token='a'*64,estimate_micros=1,
                plan_revision=0,status='uncertain',created_at=month_start()-timedelta(days=2)+timedelta(seconds=index)))
        db.commit()
    def director_ids():return [item['id'] for item in client.get('/api/usage').json()['standalone_attempts'] if item['kind']=='director']
    assert tokens[-1] not in director_ids() and len(director_ids())==100
    assert client.post(f'/api/usage/exposure/director/{tokens[0]}/review',json={'checked_provider':True}).status_code==200
    assert tokens[-1] in director_ids()
