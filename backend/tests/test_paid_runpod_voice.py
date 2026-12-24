"""Offline ledger behavior for RunPod speech; no network or audio rendering."""
from sqlalchemy import create_engine,select
from sqlalchemy.orm import sessionmaker
import pytest

from backend.database.db import Base
from backend.models import Novel,Chapter,Job,ProviderAttempt
from backend.providers import media
from backend.providers.voice import VoiceSettings
from backend.services.costing import attempts
from backend.services import paid_runpod_voice

@pytest.fixture
def ledger(monkeypatch,tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path}/voice.db');Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,expire_on_commit=False)
    monkeypatch.setattr(attempts,'Session',factory);monkeypatch.setattr(paid_runpod_voice,'Session',factory);monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    with factory() as db:
        novel=Novel(title='Voice');db.add(novel);db.flush();chapter=Chapter(novel_id=novel.id,number=1,title='One',text='Story');db.add(chapter);db.flush()
        job=Job(chapter_id=chapter.id,status='running',max_cost_micros=1000000,monthly_limit_micros=5000000,approved_estimate_token='a'*64);db.add(job);db.commit()
        return factory,job.id


def generate(job,provider,tmp_path):
    settings=VoiceSettings(provider='runpod_voice',runpod_voice_map={name:f'voice_{i}' for i,name in enumerate(media.VOICES)},runpod_micros_per_1000_characters=100000)
    return paid_runpod_voice.generate_paid_runpod_voice(job,'0:0','b'*64,2000,'a'*64,'Hello','en-us',tmp_path/'out.wav','fear',1,settings,lambda:None,provider)


def test_voice_uncertain_submission_never_resubmits(ledger,tmp_path):
    factory,job=ledger;calls=[]
    class Provider:
        def synthesize(self,*args,authorize,remote_id,on_submitted,on_response):
            assert remote_id is None and authorize();calls.append('post');raise TimeoutError('synthetic')
    with pytest.raises(TimeoutError):generate(job,Provider(),tmp_path)
    with pytest.raises(RuntimeError,match='uncertain'):generate(job,Provider(),tmp_path)
    assert calls==['post']
    with factory() as db:assert db.scalar(select(ProviderAttempt)).status=='uncertain'


def test_voice_known_remote_id_resumes_and_records_cost(ledger,tmp_path):
    factory,job=ledger;calls=[]
    class Provider:
        def synthesize(self,*args,authorize,remote_id,on_submitted,on_response):
            if remote_id is None:assert authorize();calls.append('post');on_submitted('remote-1');raise TimeoutError('synthetic')
            calls.append('poll');assert remote_id=='remote-1';on_response({'cost':0.001})
    with pytest.raises(TimeoutError):generate(job,Provider(),tmp_path)
    generate(job,Provider(),tmp_path)
    assert calls==['post','poll']
    with factory() as db:
        attempt=db.scalar(select(ProviderAttempt));assert attempt.status=='confirmed' and attempt.confirmed_micros==1000
