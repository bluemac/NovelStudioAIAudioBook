import httpx
import pytest

from backend.services.provider_status import provider_status


def test_offline_status_never_contacts_network(monkeypatch):
    monkeypatch.setenv('DIRECTOR_PROVIDER', 'mock')
    monkeypatch.setenv('IMAGE_PROVIDER', 'mock')
    monkeypatch.setattr(httpx, 'Client', lambda *a, **k: (_ for _ in ()).throw(AssertionError('unexpected network')))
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
    original=httpx.Client
    def handler(request):
        calls.append(str(request.url))
        assert request.headers['accept-encoding']=='identity'
        payload = {'models': [{'name': 'story:latest'}]} if request.url.path.endswith('/api/tags') else {'CheckpointLoaderSimple': {'input': {'required': {'ckpt_name': [['fantasy.safetensors']]}}}}
        return httpx.Response(200, json=payload)
    def client(**kwargs):
        assert not kwargs['trust_env'] and not kwargs['follow_redirects']
        return original(transport=httpx.MockTransport(handler),**kwargs)
    monkeypatch.setattr(httpx, 'Client', client)
    status = provider_status()
    assert status['director']['status'] == status['image']['status'] == 'available'
    assert len(calls)==2
    monkeypatch.setenv('COMFYUI_CHECKPOINT', 'missing.safetensors')
    assert provider_status()['image']['status'] == 'unavailable'


def test_invalid_urls_and_paid_provider_do_not_contact_network(monkeypatch):
    monkeypatch.setenv('DIRECTOR_PROVIDER', 'ollama')
    monkeypatch.setenv('OLLAMA_MODEL', 'story')
    monkeypatch.setenv('OLLAMA_URL', 'http://example.com')
    monkeypatch.setenv('IMAGE_PROVIDER', 'openai')
    monkeypatch.setenv('OPENAI_API_KEY', 'secret-value')
    monkeypatch.setattr(httpx, 'Client', lambda *a, **k: (_ for _ in ()).throw(AssertionError('unexpected network')))
    status = provider_status()
    assert status['director']['status'] == 'invalid configuration'
    assert status['image']['status'] == 'disabled'
    assert 'secret-value' not in str(status)


def test_status_marks_oversized_control_response_unavailable(monkeypatch):
    monkeypatch.setenv('DIRECTOR_PROVIDER','ollama');monkeypatch.setenv('OLLAMA_MODEL','story')
    monkeypatch.setenv('IMAGE_PROVIDER','mock')
    original=httpx.Client
    class LargeBody(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(25): yield b'x'*100_000
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(lambda request:httpx.Response(200,stream=LargeBody())),**kwargs))
    assert provider_status()['director']['status']=='unavailable'


def test_status_endpoint_reports_real_check(client, monkeypatch):
    monkeypatch.setenv('DIRECTOR_PROVIDER', 'mock')
    monkeypatch.setenv('IMAGE_PROVIDER', 'mock')
    response = client.get('/api/providers/status')
    assert response.status_code == 200
    assert set(response.json()) == {'director', 'image', 'voice', 'animation', 'render', 'hardware encoder'}
    assert response.json()['image']['status'] == 'available'


def test_paid_animation_status_is_offline_and_never_exposes_credentials(monkeypatch):
    monkeypatch.setenv('DIRECTOR_PROVIDER', 'mock'); monkeypatch.setenv('IMAGE_PROVIDER', 'mock')
    monkeypatch.setenv('VIDEO_PROVIDER', 'runway_kling')
    monkeypatch.setenv('RUNWAY_VIDEO_6S_MAX_COST_USD', '0.2')
    monkeypatch.setenv('RUNWAY_VIDEO_10S_MAX_COST_USD', '0.4')
    monkeypatch.setenv('MONTHLY_BUDGET_USD', '5')
    monkeypatch.setenv('RUNWAYML_API_SECRET', 'private-fixture')
    monkeypatch.setattr(httpx, 'Client', lambda *a, **k: (_ for _ in ()).throw(AssertionError('unexpected network')))
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION', 'false')
    assert provider_status()['animation']['status'] == 'disabled'
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION', 'true')
    status = provider_status()['animation']
    assert status['status'] == 'configured' and 'unverified' in status['detail']
    assert 'private-fixture' not in str(status)
    monkeypatch.delenv('RUNWAYML_API_SECRET')
    assert provider_status()['animation']['status'] == 'invalid configuration'


def test_hardware_status_never_claims_encoder_was_verified(monkeypatch):
    from backend.services import provider_status as status_module
    monkeypatch.setenv('DIRECTOR_PROVIDER', 'mock')
    monkeypatch.setenv('IMAGE_PROVIDER', 'mock')
    monkeypatch.setattr(status_module.shutil, 'which', lambda _name: '/fake/executable')
    for system, text in [('Linux', 'Linux containers'), ('Darwin', 'have not been tested')]:
        monkeypatch.setattr(status_module.platform, 'system', lambda: system)
        hardware = provider_status()['hardware encoder']
        assert hardware['status'] == 'unverified'
        assert text in hardware['detail']
    monkeypatch.setattr(status_module.shutil, 'which', lambda _name: None)
    assert 'not found' in provider_status()['hardware encoder']['detail']


@pytest.mark.parametrize('error_type',[RuntimeError,ValueError])
def test_voice_preview_does_not_disclose_provider_error(client, monkeypatch, tmp_path, error_type):
    from backend.api import main
    monkeypatch.setenv('DIRECTOR_PROVIDER', 'mock')
    monkeypatch.setenv('VOICE_PROVIDER', 'system')
    monkeypatch.setattr(main, 'ROOT', tmp_path)
    monkeypatch.setattr(main, 'speech', lambda *args, **kwargs: (_ for _ in ()).throw(error_type('private-provider-value')))
    novel = client.post('/api/novels', json={'title': 'Preview redaction'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'title': 'One', 'number': 1, 'text': '“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    character = client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    response = client.get(f"/api/characters/{character['id']}/voice-preview")
    assert response.status_code == 503
    assert 'private-provider-value' not in response.text
    assert 'Voice preview failed' in response.text
    # The persistent lock directory is shared across processes; failed audio
    # and temporary WAV files must still be absent.
    assert not list((tmp_path / 'cache').glob('*.wav'))
    assert {path.name for path in (tmp_path / 'cache').iterdir()} == {'preview-locks'}


def test_provider_failures_do_not_echo_external_error_content(client, monkeypatch):
    from backend.api import main
    secret = 'private-provider-response'
    def fail(*args, **kwargs):
        raise RuntimeError(secret)
    novel = client.post('/api/novels', json={'title': 'Provider redaction'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'title': 'One', 'number': 1, 'text': 'A star fell.'}).json()
    monkeypatch.setattr(main, 'configured_director', fail)
    monkeypatch.setattr(main, 'configured_extractor', fail)
    monkeypatch.setattr(main, 'configured_recipe', fail)
    responses = [client.post(f"/api/chapters/{chapter['id']}/analyze"),
                 client.post(f"/api/chapters/{chapter['id']}/continuity-proposals"),
                 client.get('/api/sound-provider'),
                 client.post(f"/api/novels/{novel['id']}/sounds/generate-local", json={'name': 'Rain', 'prompt': 'Rain on stone', 'duration': .5, 'seed': 3})]
    assert [response.status_code for response in responses] == [502, 502, 200, 503]
    assert all(secret not in response.text for response in responses)


def test_job_error_redacts_http_and_validation_inputs():
    from pydantic import BaseModel, ValidationError
    from backend.jobs.worker import public_job_error
    from backend.providers.sound.local_http import SoundSubmissionUncertain
    class Model(BaseModel):
        count: int
    try:
        Model.model_validate({'count': 'private-provider-response'})
    except ValidationError as exc:
        assert 'private-provider-response' not in public_job_error(exc)
        assert 'validation' in public_job_error(exc)
    request = httpx.Request('GET', 'http://localhost/?token=private-provider-response')
    error = httpx.ConnectError('private-provider-response', request=request)
    assert 'private-provider-response' not in public_job_error(error)
    assert 'provider request failed' in public_job_error(error)
    assert 'private-path' not in public_job_error(FileNotFoundError('private-path'))
    assert 'local file or executable' in public_job_error(FileNotFoundError('private-path'))
    assert 'private-provider-response' not in public_job_error(SoundSubmissionUncertain('private-provider-response'))
    assert public_job_error(RuntimeError('Image attempt limit reached')) == 'Image attempt limit reached'


def test_provider_failure_boundary_hides_payload_but_preserves_cancellation():
    import pytest
    from backend.jobs.worker import provider_failure_boundary
    with pytest.raises(RuntimeError, match='Voice provider failed') as caught:
        with provider_failure_boundary('voice'):
            raise RuntimeError('private-provider-response')
    assert 'private-provider-response' not in str(caught.value)
    with pytest.raises(InterruptedError, match='Cancelled by user'):
        with provider_failure_boundary('voice'):
            raise InterruptedError('Cancelled by user')


def test_media_failure_does_not_persist_process_output(monkeypatch):
    import pytest
    from backend.jobs import worker
    class FailedProcess:
        returncode = 2
        def communicate(self, timeout=None):
            return ('', 'private chapter or file path')
        def poll(self):
            return self.returncode
    monkeypatch.setattr(worker.subprocess, 'Popen', lambda *args, **kwargs: FailedProcess())
    with pytest.raises(RuntimeError, match='Media processing failed') as caught:
        worker.run(['fake-command'])
    assert 'private chapter or file path' not in str(caught.value)
    assert 'exit code 2' in str(caught.value)


def test_image_configuration_errors_do_not_echo_values(client, monkeypatch):
    from backend.api import main
    novel = client.post('/api/novels', json={'title': 'Configuration redaction'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'number': 1, 'title': 'One', 'text': 'A star fell.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    def fail(*args, **kwargs):
        raise ValueError('private configuration value')
    monkeypatch.setattr(main, 'configured_image_settings', fail)
    response = client.get(f"/api/chapters/{chapter['id']}/estimate")
    assert response.status_code == 400
    assert 'Invalid image configuration' in response.text
    assert 'private configuration value' not in response.text


def test_heartbeat_error_log_does_not_include_database_exception(monkeypatch, caplog):
    from backend.jobs import worker
    class Stop:
        calls=0
        def wait(self, seconds):
            self.calls+=1
            return self.calls>1
    def fail():
        raise RuntimeError('private database path')
    monkeypatch.setattr(worker,'Session',fail)
    worker.heartbeat(42,'owner',Stop())
    assert 'worker heartbeat failed for job 42: RuntimeError' in caplog.text
    assert 'private database path' not in caplog.text
