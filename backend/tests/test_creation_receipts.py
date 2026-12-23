"""Creation idempotency uses only isolated SQLite and local test requests."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4


def headers(key): return {'Idempotency-Key':str(key)}


def test_concurrent_novel_creation_replays_and_detects_key_reuse(client):
    key=uuid4(); payload={'title':'Idempotent novel','style':'dark fantasy'}
    def create(): return client.post('/api/novels',json=payload,headers=headers(key))
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:create(),range(2)))
    assert [response.status_code for response in responses]==[201,201]
    first,second=(response.json() for response in responses)
    assert first['id']==second['id']
    assert len([novel for novel in client.get('/api/novels').json() if novel['title']==payload['title']])==1
    receipt=client.get(f'/api/creation-receipts/{key}')
    assert receipt.json()=={'status':'committed','scope':'novel','resource_ids':[first['id']]}
    assert receipt.headers['cache-control']=='no-store'
    assert client.post('/api/novels',json={**payload,'title':'Different'},headers=headers(key)).status_code==409
    assert client.post('/api/novels',json=payload,headers={'Idempotency-Key':'bad'}).status_code==422
    missing=client.get(f'/api/creation-receipts/{uuid4()}')
    assert missing.status_code==404 and missing.headers['cache-control']=='no-store' and missing.json()['code']=='receipt_not_found'


def test_chapter_creation_replays_without_duplicate_or_cross_project_reuse(client):
    novel=client.post('/api/novels',json={'title':'Chapter receipts'}).json()
    other=client.post('/api/novels',json={'title':'Other receipts'}).json()
    key=uuid4(); payload={'title':'One','number':1,'text':'A dragon woke.'}
    url=f"/api/novels/{novel['id']}/chapters"
    first=client.post(url,json=payload,headers=headers(key));second=client.post(url,json=payload,headers=headers(key))
    assert first.status_code==second.status_code==201 and first.json()['id']==second.json()['id']
    assert len(client.get(url).json())==1
    assert client.post(url,json={**payload,'text':'Different'},headers=headers(key)).status_code==409
    assert client.post(f"/api/novels/{other['id']}/chapters",json=payload,headers=headers(key)).status_code==409
    assert client.get(f'/api/creation-receipts/{key}').json()['resource_ids']==[first.json()['id']]


def test_batch_import_replays_all_chapters_atomically(client):
    novel=client.post('/api/novels',json={'title':'Batch receipts'}).json(); key=uuid4()
    url=f"/api/novels/{novel['id']}/import-many?number=1"
    def files(): return [('files',('one.txt',b'First story','text/plain')),('files',('two.txt',b'Second story','text/plain'))]
    first=client.post(url,files=files(),headers=headers(key));second=client.post(url,files=files(),headers=headers(key))
    assert first.status_code==second.status_code==201, first.text
    assert [x['id'] for x in first.json()]==[x['id'] for x in second.json()]
    assert len(client.get(f"/api/novels/{novel['id']}/chapters").json())==2
    changed=[('files',('one.txt',b'Changed','text/plain')),('files',('two.txt',b'Second story','text/plain'))]
    assert client.post(url,files=changed,headers=headers(key)).status_code==409
    assert client.get(f'/api/creation-receipts/{key}').json()['resource_ids']==[x['id'] for x in first.json()]


def test_failed_creation_does_not_consume_operation_key(client):
    novel=client.post('/api/novels',json={'title':'Receipt rollback'}).json()
    url=f"/api/novels/{novel['id']}/chapters"
    payload={'title':'One','number':1,'text':'Original'}
    assert client.post(url,json=payload).status_code==201
    key=uuid4()
    assert client.post(url,json=payload,headers=headers(key)).status_code==409
    assert client.get(f'/api/creation-receipts/{key}').status_code==404
    created=client.post(url,json={**payload,'number':2},headers=headers(key))
    assert created.status_code==201
    assert client.get(f'/api/creation-receipts/{key}').json()['resource_ids']==[created.json()['id']]


def test_concurrent_chapter_requests_use_one_receipt(client):
    novel=client.post('/api/novels',json={'title':'Concurrent chapter receipt'}).json()
    url=f"/api/novels/{novel['id']}/chapters";key=uuid4()
    payload={'title':'One','number':1,'text':'The moon rose.'}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:client.post(url,json=payload,headers=headers(key)),range(2)))
    assert [response.status_code for response in responses]==[201,201]
    assert responses[0].json()['id']==responses[1].json()['id']
    assert len(client.get(url).json())==1


def test_single_file_import_replays_with_same_key(client):
    novel=client.post('/api/novels',json={'title':'Single import receipt'}).json();key=uuid4()
    url=f"/api/novels/{novel['id']}/import?number=1"
    def upload():return client.post(url,files={'file':('one.txt',b'A quiet forest.','text/plain')},headers=headers(key))
    first=upload();second=upload()
    assert first.status_code==second.status_code==201,first.text
    assert first.json()['id']==second.json()['id']
    assert len(client.get(f"/api/novels/{novel['id']}/chapters").json())==1


def test_receipt_write_failure_rolls_back_creation(client,monkeypatch):
    from backend.api import main
    original=main.save_receipt
    def fail(*args,**kwargs):
        raise RuntimeError('simulated receipt write failure')
    monkeypatch.setattr(main,'save_receipt',fail)
    key=uuid4();payload={'title':'Receipt write failure'}
    import pytest
    with pytest.raises(RuntimeError,match='simulated receipt write failure'):
        client.post('/api/novels',json=payload,headers=headers(key))
    monkeypatch.setattr(main,'save_receipt',original)
    assert all(novel['title']!=payload['title'] for novel in client.get('/api/novels').json())
    assert client.get(f'/api/creation-receipts/{key}').status_code==404
    created=client.post('/api/novels',json=payload,headers=headers(key))
    assert created.status_code==201


def test_abandoned_operation_cannot_create_later(client):
    key=uuid4();scope='novel';url=f'/api/creation-receipts/{key}/abandon'
    result=client.post(url,json={'scope':scope})
    assert result.status_code==200 and result.json()=={'status':'abandoned','scope':scope,'resource_ids':[]}
    assert client.post(url,json={'scope':scope}).status_code==200
    assert client.get(f'/api/creation-receipts/{key}').json()['status']=='abandoned'
    assert client.post('/api/novels',json={'title':'Must not be created'},headers=headers(key)).status_code==409
    assert all(novel['title']!='Must not be created' for novel in client.get('/api/novels').json())
    assert client.post(url,json={'scope':'chapter:1'}).status_code==409


def test_abandon_waits_for_inflight_commit_and_does_not_hide_it(client,monkeypatch):
    from threading import Event
    import time
    from backend.api import main
    entered,release,started=Event(),Event(),Event()
    original=main.save_receipt
    def pause(*args,**kwargs):
        original(*args,**kwargs);entered.set();assert release.wait(5)
    monkeypatch.setattr(main,'save_receipt',pause)
    key=uuid4();payload={'title':'Commit wins race'}
    def abandon():
        started.set();return client.post(f'/api/creation-receipts/{key}/abandon',json={'scope':'novel'})
    with ThreadPoolExecutor(max_workers=2) as pool:
        creation=pool.submit(client.post,'/api/novels',json=payload,headers=headers(key))
        assert entered.wait(5)
        cancel=pool.submit(abandon)
        try:
            assert started.wait(5);time.sleep(.1);assert not cancel.done()
        finally:release.set()
        assert creation.result(timeout=5).status_code==201
        assert cancel.result(timeout=5).status_code==409
    assert client.get(f'/api/creation-receipts/{key}').json()['status']=='committed'


def test_abandoned_batch_key_blocks_a_delayed_upload(client):
    novel=client.post('/api/novels',json={'title':'Cancelled batch'}).json();key=uuid4()
    scope=f"chapter-batch:{novel['id']}"
    assert client.post(f'/api/creation-receipts/{key}/abandon',json={'scope':scope}).status_code==200
    files=[('files',('one.txt',b'First story','text/plain'))]
    response=client.post(f"/api/novels/{novel['id']}/import-many?number=1",files=files,headers=headers(key))
    assert response.status_code==409
    assert client.get(f"/api/novels/{novel['id']}/chapters").json()==[]


def test_missing_created_record_never_causes_silent_recreation(client):
    from backend.database.db import Session
    from backend.models import Novel
    key=uuid4();payload={'title':'Removed record receipt'}
    original=client.post('/api/novels',json=payload,headers=headers(key)).json()
    with Session() as db:
        db.delete(db.get(Novel,original['id']));db.commit()
        db.add(Novel(id=original['id'],title='Replacement record',style='fantasy'));db.commit()
    receipt=client.get(f'/api/creation-receipts/{key}')
    assert receipt.status_code==410 and receipt.headers['cache-control']=='no-store'
    assert client.post('/api/novels',json=payload,headers=headers(key)).status_code==410
    assert all(novel['title']!=payload['title'] for novel in client.get('/api/novels').json())
    assert all('creation_marker' not in novel for novel in client.get('/api/novels').json())


def test_reused_chapter_id_does_not_satisfy_an_old_receipt(client):
    from backend.database.db import Session
    from backend.models import Chapter
    novel=client.post('/api/novels',json={'title':'Reused chapter ID'}).json()
    url=f"/api/novels/{novel['id']}/chapters";key=uuid4()
    payload={'title':'Original','number':1,'text':'Original text'}
    original=client.post(url,json=payload,headers=headers(key)).json()
    with Session() as db:
        db.delete(db.get(Chapter,original['id']));db.commit()
        db.add(Chapter(id=original['id'],novel_id=novel['id'],number=1,title='Replacement',text='Other text'));db.commit()
    assert client.get(f'/api/creation-receipts/{key}').status_code==410
    assert client.post(url,json=payload,headers=headers(key)).status_code==410
    assert client.get(url).json()[0]['title']=='Replacement'
    assert 'creation_marker' not in client.get(url).json()[0]


def test_unverified_receipt_requires_explicit_manual_resolution(client):
    from backend.database.db import Session
    from backend.models import Novel
    key=uuid4();payload={'title':'Manual review receipt'}
    created=client.post('/api/novels',json=payload,headers=headers(key)).json()
    endpoint=f'/api/creation-receipts/{key}/resolve-unverified'
    assert client.post(endpoint,json={'scope':'novel','acknowledge_manual_review':True}).status_code==409
    with Session() as db:
        db.get(Novel,created['id']).creation_marker=None;db.commit()
    missing=client.get(f'/api/creation-receipts/{key}')
    assert missing.status_code==410 and missing.json()['code']=='receipt_unverifiable'
    assert client.post(endpoint,json={'scope':'novel'}).status_code==422
    assert client.post(endpoint,json={'scope':'novel','acknowledge_manual_review':False}).status_code==422
    assert client.post(endpoint,json={'scope':'chapter:1','acknowledge_manual_review':True}).status_code==409
    result=client.post(endpoint,json={'scope':'novel','acknowledge_manual_review':True})
    assert result.status_code==200 and result.json()['status']=='abandoned'
    assert client.post('/api/novels',json=payload,headers=headers(key)).status_code==409
    assert client.get(f'/api/creation-receipts/{key}').json()['status']=='abandoned'


def test_reference_job_receipt_replays_even_after_job_finishes(client):
    from backend.database.db import Session
    from backend.models import ReferenceGenerationJob
    novel=client.post('/api/novels',json={'title':'Reference job receipt'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Go,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    key=uuid4();url=f"/api/characters/{character['id']}/reference-jobs"
    first=client.post(url,headers=headers(key));assert first.status_code==202,first.text
    job_id=first.json()['id']
    with Session() as db:
        db.get(ReferenceGenerationJob,job_id).status='completed';db.commit()
    replay=client.post(url,headers=headers(key))
    assert replay.status_code==202 and replay.json()['id']==job_id
    receipt=client.get(f'/api/creation-receipts/{key}').json()
    assert receipt=={'status':'committed','scope':f"reference-job:{character['id']}",'resource_ids':[job_id]}
    assert client.get(f'/api/reference-jobs/{job_id}').json()['character_id']==character['id']
    assert len(client.get(url).json())==1


def test_abandoned_reference_job_key_blocks_delayed_start(client):
    novel=client.post('/api/novels',json={'title':'Cancelled reference receipt'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Go,” Mira said.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    key=uuid4();scope=f"reference-job:{character['id']}"
    assert client.post(f'/api/creation-receipts/{key}/abandon',json={'scope':scope}).status_code==200
    url=f"/api/characters/{character['id']}/reference-jobs"
    assert client.post(url,headers=headers(key)).status_code==409
    assert client.get(url).json()==[]


def test_reused_reference_job_id_does_not_satisfy_receipt(client):
    from backend.database.db import Session
    from backend.models import ReferenceGenerationJob
    novel=client.post('/api/novels',json={'title':'Reused reference job ID'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Go,” Mira said.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    key=uuid4();url=f"/api/characters/{character['id']}/reference-jobs"
    original=client.post(url,headers=headers(key)).json()
    with Session() as db:
        db.delete(db.get(ReferenceGenerationJob,original['id']));db.commit()
        db.add(ReferenceGenerationJob(id=original['id'],character_id=character['id'],status='completed',prompt='Replacement',image_config='{}'));db.commit()
    assert client.get(f'/api/creation-receipts/{key}').status_code==410
    assert client.post(url,headers=headers(key)).status_code==410
    assert client.get(f"/api/reference-jobs/{original['id']}").json()['status']=='completed'


def test_concurrent_reference_starts_with_same_key_create_one_job(client):
    novel=client.post('/api/novels',json={'title':'Concurrent reference receipt'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Go,” Mira said.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    key=uuid4();url=f"/api/characters/{character['id']}/reference-jobs"
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:client.post(url,headers=headers(key)),range(2)))
    assert [response.status_code for response in responses]==[202,202]
    assert responses[0].json()['id']==responses[1].json()['id']
    assert len(client.get(url).json())==1
    assert client.post(f"/api/reference-jobs/{responses[0].json()['id']}/cancel").status_code==200


def test_keyed_reference_retry_replays_without_requeueing_a_later_failure(client):
    from backend.database.db import Session
    from backend.models import ReferenceGenerationJob
    novel=client.post('/api/novels',json={'title':'Reference retry receipt'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Go,” Mira said.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    job=client.post(f"/api/characters/{character['id']}/reference-jobs").json();job_id=job['id']
    with Session() as db:db.get(ReferenceGenerationJob,job_id).status='failed';db.commit()
    key=uuid4();url=f'/api/reference-jobs/{job_id}/retry'
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:client.post(url,headers=headers(key)),range(2)))
    assert [response.status_code for response in responses]==[200,200]
    assert all(response.json()['id']==job_id for response in responses)
    assert all('retry_marker' not in response.json() for response in responses)
    with Session() as db:db.get(ReferenceGenerationJob,job_id).status='failed';db.commit()
    replay=client.post(url,headers=headers(key))
    assert replay.status_code==200 and replay.json()['status']=='failed'
    receipt=client.get(f'/api/creation-receipts/{key}').json()
    assert receipt=={'status':'committed','scope':f'reference-retry:{job_id}','resource_ids':[job_id]}
    second_key=uuid4();assert client.post(url,headers=headers(second_key)).status_code==200
    assert client.get(f'/api/creation-receipts/{key}').status_code==410
    assert client.post(f'/api/reference-jobs/{job_id}/cancel').status_code==200


def test_abandoned_reference_retry_cannot_be_queued_later(client):
    from backend.database.db import Session
    from backend.models import ReferenceGenerationJob
    novel=client.post('/api/novels',json={'title':'Cancelled reference retry'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Go,” Mira said.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    job=client.post(f"/api/characters/{character['id']}/reference-jobs").json();job_id=job['id']
    with Session() as db:db.get(ReferenceGenerationJob,job_id).status='failed';db.commit()
    key=uuid4();scope=f'reference-retry:{job_id}'
    assert client.post(f'/api/creation-receipts/{key}/abandon',json={'scope':scope}).status_code==200
    assert client.post(f'/api/reference-jobs/{job_id}/retry',headers=headers(key)).status_code==409
    assert client.get(f'/api/reference-jobs/{job_id}').json()['status']=='failed'
