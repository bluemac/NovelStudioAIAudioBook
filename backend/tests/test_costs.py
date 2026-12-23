from uuid import uuid4
import base64
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from backend.database.db import Base
from backend.models import Novel, Chapter, Job, UsageReservation
from backend.providers.image import ImageSettings, OpenAIImageProvider
from backend.services.costing import budget

def test_reservations_are_atomic_across_jobs(tmp_path, monkeypatch):
    engine = create_engine(f'sqlite:///{tmp_path / "costs.db"}', connect_args={'check_same_thread':False})
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(budget, 'Session', Session)
    monkeypatch.setenv('MONTHLY_BUDGET_USD','0.03')
    with Session() as db:
        novel = Novel(title='test'); db.add(novel); db.flush()
        chapters = [Chapter(novel_id=novel.id,number=i,title='test',text='test') for i in (1,2)]
        db.add_all(chapters); db.flush()
        jobs = [Job(chapter_id=c.id, status='running', max_images=3, max_cost_micros=100000, monthly_limit_micros=30000) for c in chapters]
        db.add_all(jobs); db.commit(); ids = [j.id for j in jobs]
    def reserve(job_id):
        try: return budget.reserve_image_attempt(job_id, 20000)
        except RuntimeError: return None
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(reserve,ids))
    assert sum(result is not None for result in results) == 1
    # Raising the environment limit cannot raise the previously approved job limit.
    monkeypatch.setenv('MONTHLY_BUDGET_USD','1')
    failed_job = ids[results.index(None)]
    with pytest.raises(RuntimeError, match='Monthly spending'):
        budget.reserve_image_attempt(failed_job, 20000)
    with Session() as db:
        assert len(list(db.scalars(select(UsageReservation)))) == 1
        assert sum(job.images_attempted for job in db.scalars(select(Job))) == 1

def test_openai_image_contract_without_network(tmp_path, monkeypatch):
    data = io.BytesIO(); Image.new('RGB',(16,16),'blue').save(data, format='PNG')
    encoded = base64.b64encode(data.getvalue()).decode()
    seen = []
    def handler(request):
        seen.append(request)
        assert request.headers['authorization'] == 'Bearer test-key'
        assert request.headers['accept-encoding'] == 'identity'
        return httpx.Response(200, json={'data':[{'b64_json':encoded}], 'usage':{'input_tokens':3,'output_tokens':5}})
    original_client = httpx.Client
    def client(**kw):
        assert kw['trust_env'] is False and kw['follow_redirects'] is False
        return original_client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr('backend.providers.image.httpx.Client', client)
    monkeypatch.setattr('backend.providers.image.paid_generation_enabled', lambda: True)
    monkeypatch.setenv('OPENAI_API_KEY','test-key')
    settings = ImageSettings(provider='openai',openai_model='test-model',openai_quality='low',price_micros=20000)
    output = tmp_path / 'image.png'
    usage = OpenAIImageProvider(settings).generate('fantasy castle',output,lambda: None)
    assert usage == {'input_tokens':3,'output_tokens':5} and output.exists() and len(seen) == 1
    assert seen[0].url == 'https://api.openai.com/v1/images/generations'
    assert 'test-key' not in settings.model_dump_json()


def test_openai_image_rejects_compressed_response_without_retry(tmp_path, monkeypatch):
    import gzip
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, headers={'Content-Encoding':'gzip'}, content=gzip.compress(b'{}'))
    original_client = httpx.Client
    monkeypatch.setattr('backend.providers.image.httpx.Client', lambda **kw: original_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr('backend.providers.image.paid_generation_enabled', lambda: True)
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    settings = ImageSettings(provider='openai', openai_model='test-model', openai_quality='low', price_micros=20000)
    with pytest.raises(RuntimeError, match='uncompressed'):
        OpenAIImageProvider(settings).generate('castle', tmp_path/'image.png', lambda: None)
    assert len(calls) == 1 and not (tmp_path/'image.png').exists()


def test_openai_adapter_fails_closed_before_opening_a_connection(tmp_path, monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'fake-test-key')
    monkeypatch.setattr('backend.providers.image.httpx.Client', lambda **kw: pytest.fail('must not open a client'))
    settings = ImageSettings(provider='openai', openai_model='test-model', openai_quality='low', price_micros=20000)
    with pytest.raises(RuntimeError, match='disabled'):
        OpenAIImageProvider(settings).generate('castle', tmp_path / 'out.png', lambda: None)
    assert not (tmp_path / 'out.png').exists()

def test_paid_estimate_requires_fresh_explicit_approval(client, monkeypatch):
    monkeypatch.setenv('IMAGE_PROVIDER','openai')
    monkeypatch.setenv('OPENAI_API_KEY','fake-test-key')
    monkeypatch.setenv('OPENAI_IMAGE_MODEL','test-model')
    monkeypatch.setenv('OPENAI_IMAGE_MAX_COST_USD','0.05')
    monkeypatch.setenv('MONTHLY_BUDGET_USD','10')
    novel = client.post('/api/novels', json={'title':'Paid estimate'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'A silver tower.'}).json()
    plan = client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    url = f"/api/chapters/{chapter['id']}"
    estimate = client.get(url+'/estimate').json()
    assert estimate['estimated_max_micros'] == 50000 and estimate['confirmed_actual_micros'] is None
    assert client.post(url+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'max_cost':'0.05','paid_confirmed':True,'approved_estimate_token':estimate['estimate_token']}).status_code == 403
    monkeypatch.setattr('backend.api.main.paid_generation_enabled', lambda: True)
    assert client.post(url+'/jobs',json={'max_cost':'0.05','approved_estimate_token':estimate['estimate_token']}).status_code == 400
    assert client.post(f"/api/novels/{novel['id']}/batch-jobs",json={'chapter_ids':[chapter['id']]}).status_code == 403
    assert client.post(url+'/jobs',json={'max_cost':'0.05'}).status_code == 400
    assert client.post(url+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'max_cost':'0.01','paid_confirmed':True,'approved_estimate_token':estimate['estimate_token']}).status_code == 400
    plan['scenes'][0]['visual_prompt'] = 'a changed prompt'
    client.put(url+'/plan',json=plan)
    assert client.post(url+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'max_cost':'0.05','paid_confirmed':True,'approved_estimate_token':estimate['estimate_token']}).status_code == 400
    estimate = client.get(url+'/estimate').json()
    result = client.post(url+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'max_cost':'0.05','paid_confirmed':True,'approved_estimate_token':estimate['estimate_token']})
    assert result.status_code == 202 and 'fake-test-key' not in result.text
    client.post(f"/api/jobs/{result.json()['id']}/cancel")

def test_paid_worker_reserves_and_records_usage_without_paid_calls(client, monkeypatch):
    import shutil
    from backend.jobs import worker
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe, and a local speech engine are required')
    monkeypatch.setenv('IMAGE_PROVIDER','openai')
    monkeypatch.setattr('backend.api.main.paid_generation_enabled', lambda: True)
    monkeypatch.setattr('backend.jobs.worker.paid_generation_enabled', lambda: True)
    monkeypatch.setattr('backend.providers.image.paid_generation_enabled', lambda: True)
    monkeypatch.setenv('OPENAI_API_KEY','fake-test-key')
    monkeypatch.setenv('OPENAI_IMAGE_MODEL','test-model')
    monkeypatch.setenv('OPENAI_IMAGE_MAX_COST_USD','0.05')
    monkeypatch.setenv('MONTHLY_BUDGET_USD','10')
    picture = io.BytesIO(); Image.new('RGB',(32,32),'blue').save(picture, format='PNG')
    encoded = base64.b64encode(picture.getvalue()).decode()
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200,json={'data':[{'b64_json':encoded}], 'usage':{'input_tokens':3,'output_tokens':5,'total_tokens':8}})
    original = httpx.Client
    monkeypatch.setattr('backend.providers.image.httpx.Client', lambda **kw: original(transport=httpx.MockTransport(handler)))
    novel = client.post('/api/novels',json={'title':'Paid worker test'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The golden gate opened.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    estimate = client.get(f"/api/chapters/{chapter['id']}/estimate").json()
    job = client.post(f"/api/chapters/{chapter['id']}/jobs",headers={'Idempotency-Key':str(uuid4())},json={'max_cost':'0.05','resolution':'preview','paid_confirmed':True,'approved_estimate_token':estimate['estimate_token']}).json()
    assert worker.claim() == job['id']
    worker.execute(job['id'])
    result = client.get(f"/api/jobs/{job['id']}").json()
    assert result['status'] == 'completed', result['error']
    assert result['reserved_micros'] == 50000 and len(requests) == 1
    row = next(row for row in client.get('/api/usage').json()['reservations'] if row['job_id'] == job['id'])
    assert row['status'] == 'response_received' and '"total_tokens":8' in row['usage_json']
    assert 'fake-test-key' not in str(row)

def test_paid_timeout_remains_reserved_and_retry_cannot_exceed_limit(client, monkeypatch):
    import shutil
    from backend.jobs import worker
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe, and a local speech engine are required')
    monkeypatch.setenv('IMAGE_PROVIDER','openai')
    monkeypatch.setattr('backend.api.main.paid_generation_enabled', lambda: True)
    monkeypatch.setattr('backend.jobs.worker.paid_generation_enabled', lambda: True)
    monkeypatch.setattr('backend.providers.image.paid_generation_enabled', lambda: True)
    monkeypatch.setenv('OPENAI_API_KEY','fake-test-key')
    monkeypatch.setenv('OPENAI_IMAGE_MODEL','test-model')
    monkeypatch.setenv('OPENAI_IMAGE_MAX_COST_USD','0.05')
    monkeypatch.setenv('MONTHLY_BUDGET_USD','10')
    requests = []
    def handler(request):
        requests.append(request); raise httpx.ReadTimeout('simulated timeout',request=request)
    original = httpx.Client
    monkeypatch.setattr('backend.providers.image.httpx.Client', lambda **kw: original(transport=httpx.MockTransport(handler)))
    novel = client.post('/api/novels',json={'title':'Uncertain cost'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'The unknown lantern flickered.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    estimate = client.get(f"/api/chapters/{chapter['id']}/estimate").json()
    job = client.post(f"/api/chapters/{chapter['id']}/jobs",headers={'Idempotency-Key':str(uuid4())},json={'max_cost':'0.05','max_images':2,'resolution':'preview','paid_confirmed':True,'approved_estimate_token':estimate['estimate_token']}).json()
    assert worker.claim() == job['id']; worker.execute(job['id'])
    state = client.get(f"/api/jobs/{job['id']}").json()
    assert state['status'] == 'failed' and state['reserved_micros'] == 50000 and len(requests) == 1
    row = next(row for row in client.get('/api/usage').json()['reservations'] if row['job_id'] == job['id'])
    assert row['status'] == 'reserved' and row['usage_json'] is None
    client.post(f"/api/jobs/{job['id']}/retry")
    assert worker.claim() == job['id']; worker.execute(job['id'])
    state = client.get(f"/api/jobs/{job['id']}").json()
    assert state['status'] == 'failed' and 'spending reservation limit' in state['error'] and len(requests) == 1

def test_worker_fails_closed_for_existing_paid_job(client):
    from backend.database.db import Session
    from backend.jobs import worker
    novel = client.post('/api/novels',json={'title':'Fail closed'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'A gate.'}).json()
    plan = client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    import json
    settings = ImageSettings(provider='openai',openai_model='test-model',openai_quality='low',price_micros=50000)
    with Session() as db:
        job = Job(chapter_id=chapter['id'],plan_snapshot=json.dumps(plan),image_config=settings.model_dump_json(),max_cost_micros=50000,monthly_limit_micros=100000)
        db.add(job);db.commit();job_id=job.id
    assert worker.claim() == job_id
    worker.execute(job_id)
    result = client.get(f'/api/jobs/{job_id}').json()
    assert result['status'] == 'failed' and result['images_attempted'] == 0 and result['reserved_micros'] == 0
    assert 'disabled' in result['error']


def test_runpod_intent_prevents_duplicate_submission_and_resumes(tmp_path, monkeypatch):
    from backend.models import RemoteImageRequest
    engine = create_engine(f'sqlite:///{tmp_path / "remote.db"}')
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(budget, 'Session', Session)
    monkeypatch.setenv('MONTHLY_BUDGET_USD', '1')
    with Session() as db:
        novel = Novel(title='test'); db.add(novel); db.flush()
        chapter = Chapter(novel_id=novel.id, number=1, title='test', text='test'); db.add(chapter); db.flush()
        job = Job(chapter_id=chapter.id, status='running', max_images=3, max_cost_micros=100000, monthly_limit_micros=100000)
        db.add(job); db.commit(); job_id = job.id
    intent_id, reservation_id, remote_id = budget.reserve_or_resume_runpod(job_id, 'a' * 64, 20000)
    assert remote_id is None
    # A crash before the remote ID is persisted may have happened after the POST.
    with pytest.raises(RuntimeError, match='outcome is uncertain'):
        budget.reserve_or_resume_runpod(job_id, 'a' * 64, 20000)
    budget.record_runpod_submission(intent_id, 'remote-123')
    assert budget.reserve_or_resume_runpod(job_id, 'a' * 64, 20000) == (intent_id, reservation_id, 'remote-123')
    with pytest.raises(RuntimeError, match='no longer available'):
        budget.record_runpod_submission(intent_id, 'other-id')
    with Session() as db:
        assert db.get(Job, job_id).images_attempted == 1
        assert db.get(Job, job_id).reserved_micros == 20000
        assert len(list(db.scalars(select(UsageReservation)))) == 1
        assert len(list(db.scalars(select(RemoteImageRequest)))) == 1


def test_runpod_worker_does_not_repeat_uncertain_submission(client, monkeypatch):
    import shutil
    from backend.jobs import worker
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe, and a local speech engine are required')
    monkeypatch.setenv('IMAGE_PROVIDER', 'runpod')
    monkeypatch.setenv('RUNPOD_API_KEY', 'fake-test-key')
    monkeypatch.setenv('RUNPOD_ENDPOINT_ID', 'test-endpoint')
    monkeypatch.setenv('RUNPOD_CHECKPOINT', 'test.safetensors')
    monkeypatch.setenv('RUNPOD_IMAGE_MAX_COST_USD', '0.05')
    monkeypatch.setenv('MONTHLY_BUDGET_USD', '10')
    for path in ('backend.api.main.paid_generation_enabled', 'backend.jobs.worker.paid_generation_enabled', 'backend.providers.runpod_image.paid_generation_enabled'):
        monkeypatch.setattr(path, lambda: True)
    calls = []
    def handler(request):
        calls.append(request.url.path)
        raise httpx.ReadTimeout('simulated uncertain submission', request=request)
    original = httpx.Client
    monkeypatch.setattr('backend.providers.runpod_image.httpx.Client', lambda **kw: original(transport=httpx.MockTransport(handler)))
    novel = client.post('/api/novels', json={'title':'Runpod recovery'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'title':'One', 'number':1, 'text':'A unique silver portal appeared.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    estimate = client.get(f"/api/chapters/{chapter['id']}/estimate").json()
    response = client.post(f"/api/chapters/{chapter['id']}/jobs", headers={'Idempotency-Key':str(uuid4())}, json={'max_cost':'0.10', 'max_images':2, 'resolution':'preview', 'paid_confirmed':True,'approved_estimate_token':estimate['estimate_token']})
    assert response.status_code == 202, response.text
    job_id = response.json()['id']
    assert worker.claim() == job_id; worker.execute(job_id)
    assert client.get(f'/api/jobs/{job_id}').json()['status'] == 'failed'
    assert client.post(f'/api/jobs/{job_id}/retry').status_code == 200
    assert worker.claim() == job_id; worker.execute(job_id)
    state = client.get(f'/api/jobs/{job_id}').json()
    assert state['status'] == 'failed' and 'outcome is uncertain' in state['error']
    assert state['images_attempted'] == 1 and state['reserved_micros'] == 50000
    assert calls == ['/v2/test-endpoint/run']


def test_cost_breakdown_does_not_present_unknown_categories_as_free(client):
    novel=client.post('/api/novels',json={'title':'Honest cost estimate'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon woke.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    result=client.get(f"/api/chapters/{chapter['id']}/estimate")
    assert result.status_code==200,result.text
    estimate=result.json()
    assert estimate['plan_revision']==1
    assert estimate['total_estimate_complete'] is False
    assert set(estimate['category_estimates'])=={'language_model','voice','image','video','sound'}
    assert all(estimate['category_estimates'][name]['estimated_micros'] is None for name in ('language_model','voice','video','sound'))
    assert 'not a complete episode total' in estimate['note']


def test_paid_generation_requires_explicit_backend_opt_in(monkeypatch):
    monkeypatch.delenv('NOVELSTUDIO_ENABLE_PAID_GENERATION', raising=False)
    assert not budget.paid_generation_enabled()
    for value in ('1', 'yes', 'false', ''):
        monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION', value)
        assert not budget.paid_generation_enabled()
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION', 'true')
    assert budget.paid_generation_enabled()


def test_paid_runpod_job_requires_opt_in_confirmation_and_fresh_estimate(client, monkeypatch):
    monkeypatch.setenv('IMAGE_PROVIDER', 'runpod')
    monkeypatch.setenv('RUNPOD_API_KEY', 'fixture-key')
    monkeypatch.setenv('RUNPOD_ENDPOINT_ID', 'fixture-endpoint')
    monkeypatch.setenv('RUNPOD_CHECKPOINT', 'fixture.safetensors')
    monkeypatch.setenv('RUNPOD_IMAGE_MAX_COST_USD', '0.05')
    monkeypatch.setenv('MONTHLY_BUDGET_USD', '5')
    novel = client.post('/api/novels', json={'title':'Paid opt-in fixture'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'title':'One','number':1,'text':'A lantern glowed.'}).json()
    path = f"/api/chapters/{chapter['id']}"
    assert client.post(path+'/analyze').status_code == 200
    estimate = client.get(path+'/estimate').json()
    request = {'max_cost':'0.05','approved_estimate_token':estimate['estimate_token']}
    assert client.post(path+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={**request,'paid_confirmed':True}).status_code == 403
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION', 'true')
    assert client.get('/api/health').json()['providers']['paid_generation'] == 'enabled'
    assert client.post(path+'/jobs',json=request).status_code == 400
    assert client.post(path+'/jobs',json={**request,'paid_confirmed':True}).status_code == 400
    key = str(uuid4()); headers = {'Idempotency-Key':key}; body = {**request,'paid_confirmed':True}
    queued = client.post(path+'/jobs',headers=headers,json=body)
    assert queued.status_code == 202, queued.text
    assert 'fixture-key' not in queued.text
    assert client.post(path+'/jobs',headers=headers,json=body).json()['id'] == queued.json()['id']
    assert client.post(path+'/jobs',headers=headers,json={**body,'max_cost':'0.06'}).status_code == 409
    receipt=client.get(f'/api/creation-receipts/{key}')
    assert receipt.status_code == 200 and receipt.json()['resource_ids'] == [queued.json()['id']]
    assert client.post(f"/api/jobs/{queued.json()['id']}/cancel").status_code == 200
    assert client.post(path+'/jobs',headers=headers,json=body).json()['id'] == queued.json()['id']


def test_paid_regeneration_requires_estimate_for_exact_selection(client, monkeypatch):
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION', 'true')
    monkeypatch.setenv('IMAGE_PROVIDER', 'runpod')
    monkeypatch.setenv('RUNPOD_ENDPOINT_ID', 'fixture-endpoint')
    monkeypatch.setenv('RUNPOD_CHECKPOINT', 'fixture.safetensors')
    monkeypatch.setenv('RUNPOD_IMAGE_MAX_COST_USD', '0.05')
    monkeypatch.setenv('MONTHLY_BUDGET_USD', '5')
    novel = client.post('/api/novels', json={'title':'Regeneration fixture'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'title':'One','number':1,'text':'A tower.\n\nA tower.'}).json()
    path = f"/api/chapters/{chapter['id']}"
    plan = client.post(path+'/analyze').json()
    scene_id = plan['scenes'][0]['timeline_id']
    initial = client.get(path+'/estimate').json()
    selected = client.get(path+'/estimate', params={'regenerate_image_scene_ids':scene_id}).json()
    assert selected['estimate_token'] != initial['estimate_token']
    assert initial['image_count'] == 1
    assert selected['image_count'] == 2
    headers = {'Idempotency-Key':str(uuid4())}
    body = {'max_cost':'0.10','paid_confirmed':True,'approved_estimate_token':initial['estimate_token'],
            'regenerate_image_scene_ids':[scene_id]}
    assert client.post(path+'/jobs',headers=headers,json=body).status_code == 400
    body['approved_estimate_token'] = selected['estimate_token']
    response = client.post(path+'/jobs',headers=headers,json=body)
    assert response.status_code == 202, response.text
    assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code == 200
    assert client.get(path+'/estimate',params={'regenerate_image_scene_ids':str(uuid4())}).status_code == 400
