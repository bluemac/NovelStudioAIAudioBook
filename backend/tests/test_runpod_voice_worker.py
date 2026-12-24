"""Synthetic RunPod speech worker tests, without provider or FFmpeg calls."""
from pathlib import Path
import io
from PIL import Image
from sqlalchemy import delete,select
import pytest

from backend.database.db import Session
from backend.jobs import worker
from backend.models import Job,ProviderAttempt
from backend.providers import media
from backend.providers.voice import VoiceSettings
from backend.services import paid_runpod_voice


@pytest.mark.parametrize('failure',[False,True])
def test_worker_reserves_runpod_speech_and_does_not_repeat_uncertain_submit(client,monkeypatch,tmp_path,failure):
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true');monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    novel=client.post('/api/novels',json={'title':'Synthetic RunPod voice'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}";assert client.post(path+'/analyze').status_code==200
    queued=client.post(path+'/jobs',json={'resolution':'preview'});assert queued.status_code==202,queued.text
    job_id=queued.json()['id']
    settings=VoiceSettings(provider='runpod_voice',runpod_voice_map={name:f'voice_{i}' for i,name in enumerate(media.VOICES)},runpod_micros_per_1000_characters=100000)
    with Session() as db:
        job=db.get(Job,job_id);job.voice_config=settings.model_dump_json();job.approved_estimate_token='a'*64;job.max_cost_micros=1000000;job.monthly_limit_micros=5000000;db.commit()
    calls=[]
    class Provider:
        def synthesize(self,text,voice,output,emotion,speed,check_cancel,*,authorize,remote_id,on_submitted,on_response):
            assert remote_id is None and authorize();calls.append('post')
            if failure:raise TimeoutError('synthetic')
            on_submitted('remote-1');on_response({'cost':0.001});Path(output).write_bytes(b'synthetic speech')
    monkeypatch.setattr(paid_runpod_voice,'RunpodVoiceProvider',lambda mapping:Provider())
    monkeypatch.setattr(worker,'ROOT',tmp_path);monkeypatch.setattr(worker,'ensure_audio_cache_integrity',lambda *args:None)
    monkeypatch.setattr(worker,'duration',lambda path:1.0);monkeypatch.setattr(worker,'run',lambda args:Path(args[-1]).write_bytes(b'synthetic output'))
    image=io.BytesIO();Image.new('RGB',(64,64),'blue').save(image,format='PNG')
    class ImageProvider:
        def generate(self,prompt,output,check_cancel):output.write_bytes(image.getvalue())
    monkeypatch.setattr(worker,'image_provider',lambda settings:ImageProvider())
    try:
        assert worker.claim()==job_id;worker.execute(job_id)
        result=client.get(f'/api/jobs/{job_id}').json();assert result['status']==('failed' if failure else 'completed'),result['error']
        if failure:
            assert client.post(f'/api/jobs/{job_id}/retry').status_code==200
            assert worker.claim()==job_id;worker.execute(job_id)
            result=client.get(f'/api/jobs/{job_id}').json();assert result['status']=='failed' and 'automatic resubmission is disabled' in result['error']
        with Session() as db:
            attempt=db.scalar(select(ProviderAttempt).where(ProviderAttempt.job_id==job_id,ProviderAttempt.category=='voice'))
            assert attempt and attempt.status==('uncertain' if failure else 'confirmed')
            if not failure:assert attempt.confirmed_micros==1000
        assert calls==['post']
    finally:
        with Session() as db:
            db.execute(delete(ProviderAttempt).where(ProviderAttempt.job_id==job_id));db.get(Job,job_id).reserved_micros=0;db.commit()
