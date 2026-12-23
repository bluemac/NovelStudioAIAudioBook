import base64
import io

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from backend.providers.image import ImageSettings, configured_image_settings, image_provider
from backend.providers.runpod_image import RunpodImageProvider


def config():
    return ImageSettings(provider='runpod', runpod_endpoint_id='endpoint-123', checkpoint='sdxl.safetensors',
                         price_micros=10000, width=512, height=512, steps=4)


def fake_transport(monkeypatch, handler):
    original = httpx.Client
    monkeypatch.setattr('backend.providers.runpod_image.httpx.Client',
                        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr('backend.providers.runpod_image.paid_generation_enabled', lambda: True)
    monkeypatch.setenv('RUNPOD_API_KEY', 'test-key-never-real')
    monkeypatch.setattr('backend.providers.runpod_image.time.sleep', lambda _: None)


def test_runpod_contract_and_valid_image(monkeypatch, tmp_path):
    buffer = io.BytesIO(); Image.new('RGB', (32, 32), 'purple').save(buffer, format='PNG')
    calls = []
    def handler(request):
        calls.append(request)
        assert request.url.host == 'api.runpod.ai'
        assert request.headers['Authorization'] == 'Bearer test-key-never-real'
        assert request.headers['Accept-Encoding'] == 'identity'
        if request.url.path.endswith('/run'):
            import json
            workflow = json.loads(request.content)['input']['workflow']
            assert workflow['1']['inputs']['ckpt_name'] == 'sdxl.safetensors'
            assert workflow['2']['inputs']['text'] == 'A lantern'
            assert workflow['4']['inputs']['width'] == 512
            return httpx.Response(200, json={'id': 'job-1'})
        return httpx.Response(200, json={'status':'COMPLETED', 'output': {'images':[{'type':'base64', 'data':base64.b64encode(buffer.getvalue()).decode()}]}})
    fake_transport(monkeypatch, handler)
    path = tmp_path/'image.png'
    assert isinstance(image_provider(config()), RunpodImageProvider)
    RunpodImageProvider(config()).generate('A lantern', path, lambda: None, on_submitted=lambda _: None)
    with Image.open(path) as img: assert img.size == (32, 32)
    assert [call.method for call in calls] == ['POST', 'GET']
    assert 'test-key-never-real' not in config().model_dump_json()


def test_runpod_fail_closed_without_budget_guarantee(monkeypatch, tmp_path):
    monkeypatch.setenv('RUNPOD_API_KEY', 'test-key-never-real')
    with pytest.raises(RuntimeError, match='disabled'):
        RunpodImageProvider(config()).generate('A lantern', tmp_path/'image.png', lambda: None, on_submitted=lambda _: None)


def test_runpod_cancel_after_submission_and_no_resubmission(monkeypatch, tmp_path):
    calls = []
    def handler(request):
        calls.append(request.url.path)
        if request.url.path.endswith('/run'): return httpx.Response(200, json={'id':'job-1'})
        if request.url.path.endswith('/cancel/job-1'): return httpx.Response(200, json={'status':'CANCELLED'})
        raise AssertionError('Unexpected request')
    fake_transport(monkeypatch, handler)
    count = 0
    def cancel():
        nonlocal count
        count += 1
        if count > 2: raise InterruptedError('Cancelled')
    with pytest.raises(InterruptedError): RunpodImageProvider(config()).generate('A lantern', tmp_path/'image.png', cancel, on_submitted=lambda _: None)
    assert calls == ['/v2/endpoint-123/run', '/v2/endpoint-123/cancel/job-1']


def test_runpod_rejects_malformed_output_and_invalid_settings(monkeypatch, tmp_path):
    def handler(request):
        if request.method == 'POST': return httpx.Response(200, json={'id':'job-1'})
        return httpx.Response(200, json={'status':'COMPLETED', 'output': {'images':[{'type':'s3_url', 'data':'https://example.com'}]}})
    fake_transport(monkeypatch, handler)
    with pytest.raises(RuntimeError, match='unsupported or oversized'):
        RunpodImageProvider(config()).generate('A lantern', tmp_path/'image.png', lambda: None, on_submitted=lambda _: None)
    with pytest.raises(ValidationError): ImageSettings(provider='runpod', runpod_endpoint_id='../bad', checkpoint='x', price_micros=1)
    monkeypatch.setenv('IMAGE_PROVIDER', 'runpod')
    monkeypatch.setenv('RUNPOD_ENDPOINT_ID', 'endpoint-123')
    monkeypatch.setenv('RUNPOD_CHECKPOINT', 'sdxl.safetensors')
    monkeypatch.setenv('RUNPOD_IMAGE_MAX_COST_USD', '0.01')
    monkeypatch.setenv('MONTHLY_BUDGET_USD', '5')
    assert configured_image_settings().price_micros == 10000


def test_runpod_paid_jobs_rejected_before_enqueue(client, monkeypatch):
    monkeypatch.setenv('IMAGE_PROVIDER', 'runpod')
    monkeypatch.setenv('RUNPOD_ENDPOINT_ID', 'endpoint-123')
    monkeypatch.setenv('RUNPOD_CHECKPOINT', 'sdxl.safetensors')
    monkeypatch.setenv('RUNPOD_IMAGE_MAX_COST_USD', '0.01')
    monkeypatch.setenv('MONTHLY_BUDGET_USD', '5')
    novel = client.post('/api/novels', json={'title':'Runpod guard'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'title':'One','number':1,'text':'A lantern glowed.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    response = client.post(f"/api/chapters/{chapter['id']}/jobs", json={'resolution':'preview', 'max_cost':'1'})
    assert response.status_code == 403
    assert 'disabled' in response.text
    assert client.get('/api/providers/status').json()['image']['status'] == 'disabled'


def test_runpod_does_not_resubmit_after_uncertain_post(monkeypatch, tmp_path):
    calls = []
    def handler(request):
        calls.append(request.url.path)
        raise httpx.ReadTimeout('Connection lost after submission', request=request)
    fake_transport(monkeypatch, handler)
    with pytest.raises(httpx.ReadTimeout):
        RunpodImageProvider(config()).generate('A lantern', tmp_path/'image.png', lambda: None, on_submitted=lambda _: None)
    assert calls == ['/v2/endpoint-123/run']


def test_runpod_retries_transient_status_without_resubmitting(monkeypatch, tmp_path):
    buffer = io.BytesIO(); Image.new('RGB', (8, 8)).save(buffer, format='PNG')
    calls = []
    def handler(request):
        calls.append(request.method)
        if request.method == 'POST': return httpx.Response(200, json={'id':'job-1'})
        if calls.count('GET') < 3: return httpx.Response(503)
        return httpx.Response(200, json={'status':'COMPLETED', 'output':{'images':[{'type':'base64','data':base64.b64encode(buffer.getvalue()).decode()}]}})
    fake_transport(monkeypatch, handler)
    RunpodImageProvider(config()).generate('A lantern', tmp_path/'image.png', lambda: None, on_submitted=lambda _: None)
    assert calls == ['POST', 'GET', 'GET', 'GET']


def test_runpod_does_not_cancel_an_invalid_job_id(monkeypatch, tmp_path):
    calls = []
    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={'id':'../invalid'})
    fake_transport(monkeypatch, handler)
    with pytest.raises(RuntimeError, match='valid job ID'):
        RunpodImageProvider(config()).generate('A lantern', tmp_path/'image.png', lambda: None, on_submitted=lambda _: None)
    assert calls == ['/v2/endpoint-123/run']


def test_resume_known_remote_job_without_submitting(monkeypatch, tmp_path):
    buffer = io.BytesIO(); Image.new('RGB', (8, 8)).save(buffer, format='PNG')
    calls = []
    def handler(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(200, json={'status':'COMPLETED', 'output':{'images':[{'type':'base64','data':base64.b64encode(buffer.getvalue()).decode()}]}})
    fake_transport(monkeypatch, handler)
    RunpodImageProvider(config()).generate('A lantern', tmp_path/'image.png', lambda: None, remote_id='known-123')
    assert calls == [('GET', '/v2/endpoint-123/status/known-123')]


def test_submission_requires_persistent_callback(monkeypatch, tmp_path):
    fake_transport(monkeypatch, lambda request: pytest.fail('No request should be made'))
    with pytest.raises(RuntimeError, match='durable submission callback'):
        RunpodImageProvider(config()).generate('A lantern', tmp_path/'image.png', lambda: None)


def test_runpod_rejects_compressed_submission_response(monkeypatch, tmp_path):
    import gzip
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, headers={'Content-Encoding':'gzip'}, content=gzip.compress(b'{"id":"job-1"}'))
    fake_transport(monkeypatch, handler)
    with pytest.raises(RuntimeError, match='uncompressed'):
        RunpodImageProvider(config()).generate('A lantern', tmp_path/'image.png', lambda: None, on_submitted=lambda _: None)
    assert len(calls) == 1


def test_runpod_reference_uses_documented_worker_input_without_network(monkeypatch, tmp_path):
    import json
    import hashlib
    buffer = io.BytesIO(); Image.new('RGB', (32, 32), 'purple').save(buffer, format='PNG')
    image_data = buffer.getvalue(); reference_name='novelstudio-' + hashlib.sha256(image_data).hexdigest() + '.png'; calls = []
    def handler(request):
        calls.append(request.url.path)
        if request.method == 'POST':
            payload = json.loads(request.content)['input']
            assert payload['images'] == [{'name':reference_name,'image':base64.b64encode(image_data).decode()}]
            assert payload['workflow']['8']['inputs']['image'] == reference_name
            assert payload['workflow']['5']['inputs']['latent_image'] == ['10', 0]
            assert payload['workflow']['5']['inputs']['denoise'] == 0.55
            return httpx.Response(200, json={'id':'job-reference'})
        return httpx.Response(200, json={'status':'COMPLETED', 'output':{'images':[{'type':'base64','data':base64.b64encode(image_data).decode()}]}})
    fake_transport(monkeypatch, handler)
    reference = tmp_path/'reference.png'; reference.write_bytes(image_data)
    output = tmp_path/'output.png'
    RunpodImageProvider(config()).generate('A lantern', output, lambda: None, reference=reference, on_submitted=lambda _: None)
    assert calls == ['/v2/endpoint-123/run', '/v2/endpoint-123/status/job-reference']
    assert output.is_file()


def test_runpod_rejects_oversized_reference_before_network(monkeypatch, tmp_path):
    from backend.providers import runpod_image
    monkeypatch.setattr(runpod_image, 'MAX_REFERENCE_BYTES', 64)
    monkeypatch.setattr(runpod_image, 'paid_generation_enabled', lambda: True)
    monkeypatch.setenv('RUNPOD_API_KEY', 'fixture-key')
    monkeypatch.setattr(runpod_image.httpx, 'Client', lambda **kwargs: pytest.fail('No network client should be opened'))
    reference = tmp_path/'large.png'; reference.write_bytes(b'x' * 65)
    with pytest.raises(RuntimeError, match='valid PNG'):
        RunpodImageProvider(config()).generate('A lantern', tmp_path/'out.png', lambda: None, reference=reference, on_submitted=lambda _: None)
