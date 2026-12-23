"""Offline attempt-ledger tests, no provider requests or media rendering."""
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
import pytest

from backend.database.db import Base
from backend.models import Novel,Chapter,Job,ProviderAttempt
from backend.services.costing import attempts
from backend.services import paid_video

@pytest.fixture
def ledger(monkeypatch,tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path}/video.db');Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,expire_on_commit=False)
    monkeypatch.setattr(attempts,'Session',factory);monkeypatch.setattr(paid_video,'Session',factory)
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    with factory() as db:
        novel=Novel(title='Video');db.add(novel);db.flush();chapter=Chapter(novel_id=novel.id,number=1,title='One',text='Story');db.add(chapter);db.flush()
        job=Job(chapter_id=chapter.id,status='running',max_cost_micros=1000000,monthly_limit_micros=5000000,approved_estimate_token='a'*64);db.add(job);db.commit()
        return factory,job.id


def generate(job,provider,tmp_path):
    return paid_video.generate_paid_video(job,'scene-1','b'*64,200000,'a'*64,tmp_path/'image.png','motion',6,tmp_path/'output.mp4',lambda:None,provider)


def test_uncertain_video_submission_never_resubmits(ledger,tmp_path):
    factory,job=ledger;calls=[]
    class Provider:
        def generate(self,*args,authorize,remote_id,on_submitted,on_response):
            assert remote_id is None and authorize();calls.append('post');raise TimeoutError('synthetic')
    with pytest.raises(TimeoutError):generate(job,Provider(),tmp_path)
    with pytest.raises(RuntimeError,match='uncertain'):generate(job,Provider(),tmp_path)
    assert calls==['post']
    with factory() as db:
        attempt=db.scalar(select(ProviderAttempt));assert attempt.status=='uncertain' and attempt.reserved_micros==200000


def test_video_with_remote_id_resumes_poll_and_records_provider_cost(ledger,tmp_path):
    factory,job=ledger;calls=[]
    class Provider:
        def generate(self,*args,authorize,remote_id,on_submitted,on_response):
            if remote_id is None:
                assert authorize();calls.append('post');on_submitted('remote-1');raise TimeoutError('synthetic')
            calls.append('poll');assert remote_id=='remote-1';on_response({'cost':0.19})
    with pytest.raises(TimeoutError):generate(job,Provider(),tmp_path)
    with pytest.raises(RuntimeError,match='different'):
        paid_video.generate_paid_video(job,'scene-1','c'*64,200000,'a'*64,tmp_path/'image.png','changed',6,tmp_path/'output.mp4',lambda:None,Provider())
    generate(job,Provider(),tmp_path)
    assert calls==['post','poll']
    with factory() as db:
        attempt=db.scalar(select(ProviderAttempt));assert attempt.status=='confirmed' and attempt.confirmed_micros==190000
