import httpx

from backend.services.provider_status import provider_status


def test_offline_status_never_contacts_network(monkeypatch):
    monkeypatch.setenv('DIRECTOR_PROVIDER', 'mock')
    monkeypatch.setenv('IMAGE_PROVIDER', 'mock')
    monkeypatch.setattr(httpx, 'get', lambda *a, **k: (_ for _ in ()).throw(AssertionError('unexpected network')))
    status = provider_status()
    assert status['director']['status'] == 'available'
    assert status['image']['status'] == 'available'
    assert 'placeholder' in status['image']['detail']


def test_local_model_and_checkpoint_checks(monkeypatch):
    monkeypatch.setenv('DIRECTOR_PROVIDER', 'ollama')
    monkeypatch.setenv('OLLAMA_MODEL', 'story')
    monkeypatch.setenv('IMAGE_PROVIDER', 'comfyui')
    monkeypatch.setenv('COMFYUI_CHECKPOINT', 'fantasy.safetensors')
    calls = []
    def get(url, **kwargs):
        calls.append((url, kwargs))
        payload = {'models': [{'name': 'story:latest'}]} if url.endswith('/api/tags') else {'CheckpointLoaderSimple': {'input': {'required': {'ckpt_name': [['fantasy.safetensors']]}}}}
        return httpx.Response(200, json=payload, request=httpx.Request('GET', url))
    monkeypatch.setattr(httpx, 'get', get)
    status = provider_status()
    assert status['director']['status'] == status['image']['status'] == 'available'
    assert all(not options['trust_env'] and not options['follow_redirects'] for _, options in calls)
    monkeypatch.setenv('COMFYUI_CHECKPOINT', 'missing.safetensors')
    assert provider_status()['image']['status'] == 'unavailable'


def test_invalid_urls_and_paid_provider_do_not_contact_network(monkeypatch):
    monkeypatch.setenv('DIRECTOR_PROVIDER', 'ollama')
    monkeypatch.setenv('OLLAMA_MODEL', 'story')
    monkeypatch.setenv('OLLAMA_URL', 'http://example.com')
    monkeypatch.setenv('IMAGE_PROVIDER', 'openai')
    monkeypatch.setenv('OPENAI_API_KEY', 'secret-value')
    monkeypatch.setattr(httpx, 'get', lambda *a, **k: (_ for _ in ()).throw(AssertionError('unexpected network')))
    status = provider_status()
    assert status['director']['status'] == 'invalid configuration'
    assert status['image']['status'] == 'disabled'
    assert 'secret-value' not in str(status)


def test_status_endpoint_reports_real_check(client, monkeypatch):
    monkeypatch.setenv('DIRECTOR_PROVIDER', 'mock')
    monkeypatch.setenv('IMAGE_PROVIDER', 'mock')
    response = client.get('/api/providers/status')
    assert response.status_code == 200
    assert set(response.json()) == {'director', 'image', 'voice', 'render'}
    assert response.json()['image']['status'] == 'available'
