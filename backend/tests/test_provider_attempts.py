"""Offline accounting tests; these services never make provider requests."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from backend.database.db import Base
from backend.models import Novel, Chapter, Job, ProviderAttempt, UsageReservation
from backend.services.costing import attempts, budget

TOKEN='a'*64
HASH='b'*64

@pytest.fixture
def ledger(tmp_path,monkeypatch):
    engine=create_engine(f'sqlite:///{tmp_path}/ledger.db',connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine);factory=sessionmaker(bind=engine,expire_on_commit=False)
    monkeypatch.setattr(attempts,'Session',factory);monkeypatch.setattr(budget,'Session',factory)
    monkeypatch.setenv('MONTHLY_BUDGET_USD','0.03')
    with factory() as db:
        novel=Novel(title='Ledger');db.add(novel);db.flush()
        chapters=[Chapter(novel_id=novel.id,number=n,title='Chapter',text='story') for n in (1,2)]
        db.add_all(chapters);db.flush()
        jobs=[Job(chapter_id=c.id,status='running',max_cost_micros=30000,monthly_limit_micros=30000,approved_estimate_token=TOKEN) for c in chapters]
        db.add_all(jobs);db.commit();ids=[j.id for j in jobs]
    return factory,ids


def begin(job_id,category='voice',item='segment-1',reserve=20000,token=TOKEN):
    return attempts.begin_attempt(job_id,provider='fake',category=category,item_key=item,request_hash=HASH,estimate_micros=reserve,reserve_micros=reserve,approved_estimate_token=token)


def test_concurrent_reservations_and_duplicate_intents(ledger):
    factory,ids=ledger
    def try_begin(job):
        try:return begin(job)
        except RuntimeError:return None
    with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(try_begin,ids))
    assert sum(x is not None for x in results)==1
    winner=ids[0] if results[0] else ids[1]; attempt_id=(results[0] or results[1])[0]
    assert begin(winner)==(attempt_id,False)
    with pytest.raises(RuntimeError,match='different'): begin(winner,reserve=10000)
    with factory() as db:
        assert budget.monthly_reserved(db)==20000 and len(list(db.scalars(select(ProviderAttempt))))==1


def test_uncertain_submission_cancellation_and_confirmed_receipts(ledger):
    factory,ids=ledger;attempt_id,created=begin(ids[0]);assert created
    # Crash before recording a remote ID: retry can never submit again.
    assert begin(ids[0])==(attempt_id,False)
    with pytest.raises(RuntimeError,match='uncertain'):attempts.resume_attempt(attempt_id)
    attempts.mark_uncertain(attempt_id,cancelled=True)
    attempts.mark_uncertain(attempt_id)
    with factory() as db: assert db.get(ProviderAttempt,attempt_id).status=='cancelled_uncertain'
    attempts.record_submission(attempt_id,'remote-123')
    attempts.record_submission(attempt_id,'remote-123')
    with pytest.raises(RuntimeError,match='different'): attempts.record_submission(attempt_id,'remote-other')
    assert attempts.resume_attempt(attempt_id)=='remote-123'
    attempts.record_response(attempt_id)
    with factory() as db:
        row=db.get(ProviderAttempt,attempt_id);assert row.confirmed_micros is None and row.status=='cancelled_uncertain'
    attempts.record_confirmed_charge(attempt_id,25000,evidence_kind='invoice',evidence_reference='invoice-42')
    attempts.record_confirmed_charge(attempt_id,25000,evidence_kind='invoice',evidence_reference='invoice-42')
    with pytest.raises(RuntimeError,match='Conflicting'): attempts.record_confirmed_charge(attempt_id,20000,evidence_kind='invoice',evidence_reference='invoice-42')
    with factory() as db:
        assert budget.monthly_reserved(db)==25000 and db.get(Job,ids[0]).reserved_micros==25000
    with pytest.raises(RuntimeError,match='Monthly'):begin(ids[1],category='sound',reserve=10000)


def test_stale_approval_invalid_budget_and_categories(ledger,monkeypatch):
    factory,ids=ledger
    with pytest.raises(RuntimeError,match='stale'):begin(ids[0],token='c'*64)
    with pytest.raises(ValueError):begin(ids[0],category='unsupported')
    with pytest.raises(ValueError):begin(ids[0],reserve=0)
    with factory() as db:
        job=db.get(Job,ids[0]);job.cancel_requested=1;db.commit()
    with pytest.raises(InterruptedError):begin(ids[0])
    with factory() as db:
        job=db.get(Job,ids[0]);job.cancel_requested=0;job.monthly_limit_micros=0;db.commit()
    with pytest.raises(RuntimeError,match='No approved'):begin(ids[0])
    with factory() as db:
        job=db.get(Job,ids[0]);job.monthly_limit_micros=30000;db.commit()
    monkeypatch.delenv('MONTHLY_BUDGET_USD')
    with pytest.raises(ValueError,match='MONTHLY_BUDGET'):begin(ids[0])


def test_unreconciled_exposure_carries_into_new_month(ledger):
    from datetime import timedelta
    factory, ids = ledger
    attempt_id, _ = begin(ids[0])
    old = budget.month_start() - timedelta(days=1)
    with factory() as db:
        row = db.get(ProviderAttempt, attempt_id)
        row.created_at = old; row.updated_at = old; db.commit()
        assert budget.monthly_reserved(db) == 20000
    with pytest.raises(RuntimeError, match='Monthly'): begin(ids[1], reserve=20000)
    attempts.record_confirmed_charge(attempt_id, 21000, evidence_kind='invoice', evidence_reference='invoice-old')
    with factory() as db:
        assert budget.monthly_reserved(db) == 21000
        # Once settled in an earlier month, it is no longer outstanding.
        row = db.get(ProviderAttempt, attempt_id); row.updated_at = old; db.commit()
        assert budget.monthly_reserved(db) == 0


def test_old_legacy_reservations_remain_until_confirmed(ledger):
    from datetime import timedelta
    factory, ids = ledger
    with factory() as db:
        row = UsageReservation(job_id=ids[0], provider='old', category='image', amount_micros=17000,
                               created_at=budget.month_start() - timedelta(days=1))
        db.add(row); db.commit()
        assert budget.monthly_reserved(db) == 17000
    with pytest.raises(RuntimeError, match='Monthly'): begin(ids[1], reserve=20000)


@pytest.mark.parametrize('amount', [-1, True, 0.1, 1_000_000_000_001])
def test_invalid_image_reservations_do_not_change_ledger(ledger, amount):
    factory, ids = ledger
    with pytest.raises(ValueError, match='non-negative integer'):
        budget.reserve_image_attempt(ids[0], amount)
    with factory() as db:
        assert db.get(Job, ids[0]).reserved_micros == 0
        assert budget.monthly_reserved(db) == 0


def test_legacy_runpod_intent_is_bridged_without_double_count(ledger):
    factory,ids=ledger
    with factory() as db:
        job=db.get(Job,ids[0]);job.max_images=2;db.commit()
    intent,reservation,remote=budget.reserve_or_resume_runpod(ids[0],HASH,20000)
    assert remote is None
    with factory() as db:
        row=db.scalar(select(ProviderAttempt));assert row.legacy_reservation_id==reservation
        assert budget.monthly_reserved(db)==20000
    budget.record_runpod_submission(intent,'remote-1');budget.record_runpod_submission(intent,'remote-1')
    with pytest.raises(RuntimeError, match='pricing differs'):
        budget.reserve_or_resume_runpod(ids[0], HASH, 10000)
    budget.record_provider_usage(reservation,{'total_tokens':20})
    with factory() as db:
        row=db.scalar(select(ProviderAttempt));assert row.remote_id=='remote-1' and row.status=='response_received'
        assert row.confirmed_micros is None and budget.monthly_reserved(db)==20000


def test_legacy_attempt_carries_without_double_counting_across_months(ledger):
    from datetime import timedelta
    factory, ids = ledger
    _, reservation_id, _ = budget.reserve_or_resume_runpod(ids[0], HASH, 20000)
    old = budget.month_start() - timedelta(days=1)
    with factory() as db:
        reservation = db.get(UsageReservation, reservation_id)
        attempt = db.scalar(select(ProviderAttempt).where(ProviderAttempt.legacy_reservation_id == reservation_id))
        attempt_id = attempt.id
        reservation.created_at = old; attempt.created_at = old; attempt.updated_at = old
        db.commit()
        assert budget.monthly_reserved(db) == 20000
    attempts.record_confirmed_charge(attempt_id, 25000, evidence_kind='invoice', evidence_reference='receipt-old')
    with factory() as db:
        assert budget.monthly_reserved(db) == 25000
        db.get(ProviderAttempt, attempt_id).updated_at = old; db.commit()
        assert budget.monthly_reserved(db) == 0


def test_usage_api_distinguishes_unknown_and_confirmed_without_exposing_receipts(client,monkeypatch):
    from backend.database.db import Session
    monkeypatch.setenv('MONTHLY_BUDGET_USD','1')
    before=client.get('/api/usage').json()
    novel=client.post('/api/novels',json={'title':'Usage view'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A tower.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={}).json()
    with Session() as db:
        record=db.get(Job,job['id']);record.status='running';record.max_cost_micros=50000;record.monthly_limit_micros=1000000;record.approved_estimate_token=TOKEN;db.commit()
    attempt_id,_=begin(job['id'],reserve=10000)
    attempts.record_submission(attempt_id,'remote-private')
    mid=client.get('/api/usage').json()
    assert mid['monthly_reserved_micros']==before['monthly_reserved_micros']+10000
    local_estimate=client.get(f"/api/chapters/{chapter['id']}/estimate").json()
    assert local_estimate['provider']=='mock'
    assert local_estimate['monthly_reserved_micros']==mid['monthly_reserved_micros']
    assert mid['monthly_estimated_micros']==before['monthly_estimated_micros']+10000
    assert mid['monthly_unknown_charge_count']==before['monthly_unknown_charge_count']+1
    attempts.record_confirmed_charge(attempt_id,9000,evidence_kind='provider_receipt',evidence_reference='receipt-private')
    response=client.get('/api/usage');after=response.json()
    assert after['monthly_known_confirmed_micros']==before['monthly_known_confirmed_micros']+9000
    assert after['lifetime_known_confirmed_micros']==before['lifetime_known_confirmed_micros']+9000
    assert after['monthly_unknown_charge_count']==before['monthly_unknown_charge_count']
    assert after['confirmed_actual_micros'] is None
    assert 'remote-private' not in response.text and 'receipt-private' not in response.text and TOKEN not in response.text
    capability=client.get('/api/cost-capabilities').json()
    assert capability['paid_enabled'] is False and all(p['status']=='disabled' for p in capability['providers'])
    with Session() as db:
        record=db.get(Job,job['id']);record.status='cancelled';db.commit()


def test_nonresumable_image_intent_never_resubmits_after_unknown_or_partial_response(ledger):
    factory,ids=ledger
    with factory() as db:
        job=db.get(Job,ids[0]);job.max_images=3;db.commit()
    reservation=budget.reserve_openai_image_attempt(ids[0],HASH,10000)
    with pytest.raises(RuntimeError,match='resubmission is disabled'):
        budget.reserve_openai_image_attempt(ids[0],HASH,10000)
    budget.record_provider_usage(reservation,{'input_tokens':5})
    with pytest.raises(RuntimeError,match='resubmission is disabled'):
        budget.reserve_openai_image_attempt(ids[0],HASH,10000)
    with factory() as db:
        row=db.scalar(select(ProviderAttempt));assert row.status=='response_received' and row.confirmed_micros is None
        assert budget.monthly_reserved(db)==10000 and db.get(Job,ids[0]).images_attempted==1


def test_legacy_attempt_cannot_be_desynchronized_via_generic_callbacks(ledger):
    factory,ids=ledger
    with factory() as db:
        job=db.get(Job,ids[0]);job.max_images=2;db.commit()
    intent,reservation,_=budget.reserve_or_resume_runpod(ids[0],HASH,10000)
    with factory() as db: attempt_id=db.scalar(select(ProviderAttempt.id))
    with pytest.raises(RuntimeError,match='image adapter'):attempts.record_submission(attempt_id,'other')
    with pytest.raises(RuntimeError,match='image adapter'):attempts.record_response(attempt_id)
    budget.record_runpod_submission(intent,'legitimate')
    assert attempts.resume_attempt(attempt_id)=='legitimate'


def test_late_remote_id_preserves_prior_response_or_confirmed_status(ledger):
    factory,ids=ledger
    attempt_id,_=begin(ids[0],reserve=10000)
    attempts.record_response(attempt_id)
    attempts.record_submission(attempt_id,'remote-late')
    with factory() as db: assert db.get(ProviderAttempt,attempt_id).status=='response_received'
    other,_=begin(ids[0],category='sound',item='effect-1',reserve=10000)
    attempts.record_confirmed_charge(other,5000,evidence_kind='invoice',evidence_reference='receipt-1')
    attempts.record_submission(other,'remote-later')
    with factory() as db:
        row=db.get(ProviderAttempt,other);assert row.status=='confirmed' and row.remote_id=='remote-later'


def test_usage_counts_unresolved_previous_month(client,monkeypatch):
    from datetime import timedelta
    from backend.database.db import Session
    monkeypatch.setenv('MONTHLY_BUDGET_USD','1')
    before=client.get('/api/usage').json()
    novel=client.post('/api/novels',json={'title':'Previous month exposure'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A tower.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    job=client.post(f"/api/chapters/{chapter['id']}/jobs",json={}).json()
    with Session() as db:
        record=db.get(Job,job['id']);record.status='running';record.max_cost_micros=50000;record.monthly_limit_micros=1000000;record.approved_estimate_token=TOKEN;db.commit()
    attempt_id,_=begin(job['id'],reserve=10000)
    with Session() as db:
        attempt=db.get(ProviderAttempt,attempt_id)
        attempt.created_at=budget.month_start()-timedelta(days=1)
        db.commit()
    after=client.get('/api/usage').json()
    assert after['monthly_unknown_charge_count']==before['monthly_unknown_charge_count']+1
    assert after['monthly_reserved_micros']==before['monthly_reserved_micros']+10000
    with Session() as db:
        record=db.get(Job,job['id']);record.status='cancelled';db.commit()
