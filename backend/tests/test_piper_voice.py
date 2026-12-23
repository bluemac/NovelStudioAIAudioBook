"""Piper contract tests: subprocesses are simulated and no model is run."""
import io
import json
import subprocess
import wave

import pytest

from backend.providers import media, voice


def wav_data():
    output = io.BytesIO()
    with wave.open(output, 'wb') as wav:
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(8000)
        wav.writeframes(b'\0\0' * 800)
    return output.getvalue()


@pytest.fixture
def settings(monkeypatch, tmp_path):
    executable = tmp_path / 'piper'
    executable.write_bytes(b'executable')
    executable.chmod(0o755)
    mapping = {}
    for index, key in enumerate(media.VOICES):
        path = tmp_path / f'{index}.onnx'
        path.write_bytes(f'model {index}'.encode())
        (tmp_path / f'{index}.onnx.json').write_text('{}')
        mapping[key] = path.name
    monkeypatch.setenv('VOICE_PROVIDER', 'piper')
    monkeypatch.setenv('PIPER_EXECUTABLE', str(executable))
    monkeypatch.setenv('PIPER_MODEL_DIR', str(tmp_path))
    monkeypatch.setenv('PIPER_VOICE_MAP', json.dumps(mapping))
    return voice.configured_voice_settings()


def test_piper_uses_stdin_and_validates_output(settings, monkeypatch, tmp_path):
    calls = []
    class Process:
        returncode = 0
        def __init__(self, command, **kwargs):
            calls.append((command, kwargs))
            self.output = command[command.index('--output_file') + 1]
        def communicate(self, input=None, timeout=None):
            calls.append(input)
            from pathlib import Path
            Path(self.output).write_bytes(wav_data())
        def poll(self): return 0
    monkeypatch.setattr(voice.subprocess, 'Popen', Process)
    target = tmp_path / 'speech.wav'
    voice.voice_provider(settings).synthesize('A secret spell', 'en-us', target, 'anger', 1.25, lambda: None)
    command, kwargs = calls[0]
    assert calls[1] == b'A secret spell'
    assert 'A secret spell' not in command
    assert command[command.index('--length_scale') + 1] == '0.8'
    assert kwargs['stdin'] == subprocess.PIPE
    assert target.read_bytes() == wav_data()


def test_piper_refuses_changed_model_before_start(settings, monkeypatch, tmp_path):
    from pathlib import Path
    Path(settings.piper_models['en-us']['path']).write_bytes(b'changed')
    monkeypatch.setattr(voice.subprocess, 'Popen', lambda *a, **kw: pytest.fail('must not start'))
    with pytest.raises(RuntimeError, match='changed'):
        voice.voice_provider(settings).synthesize('text', 'en-us', tmp_path / 'out.wav', '', 1, lambda: None)


def test_piper_invalid_configuration_and_path_escape(settings, monkeypatch, tmp_path):
    mapping = {key: '../outside.onnx' for key in media.VOICES}
    (tmp_path.parent / 'outside.onnx').write_bytes(b'x')
    monkeypatch.setenv('PIPER_VOICE_MAP', json.dumps(mapping))
    with pytest.raises(ValueError): voice.configured_voice_settings()
    monkeypatch.setenv('PIPER_VOICE_MAP', '{}')
    with pytest.raises(ValueError, match='every application voice'): voice.configured_voice_settings()


def test_piper_cancellation_kills_process_and_cleans_output(settings, monkeypatch, tmp_path):
    target = tmp_path / 'out.wav'
    class Process:
        returncode = None
        killed = False
        def __init__(self, *args, **kwargs): pass
        def communicate(self, input=None, timeout=None):
            if timeout: raise subprocess.TimeoutExpired('piper', timeout)
        def poll(self): return None if not self.killed else -9
        def kill(self): self.killed = True
    process = Process()
    def start(*args, **kwargs):
        target.write_bytes(b'partial')
        return process
    monkeypatch.setattr(voice.subprocess, 'Popen', start)
    def check():
        if target.exists(): raise RuntimeError('cancelled')
    with pytest.raises(RuntimeError, match='cancelled'):
        voice.voice_provider(settings).synthesize('text', 'en-us', target, '', 1, check)
    assert process.killed and not target.exists()


def test_piper_hash_verification_checks_cancellation(settings, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(voice.subprocess, 'Popen', lambda *a, **kw: pytest.fail('must not start'))
    def check():
        calls.append(True)
        if len(calls) == 2: raise InterruptedError('Cancelled by user')
    with pytest.raises(InterruptedError, match='Cancelled'):
        voice.voice_provider(settings).synthesize('text','en-us',tmp_path/'out.wav','',1,check)
    assert len(calls) == 2


def test_piper_rejects_invalid_wav_and_cleans_output(settings, monkeypatch, tmp_path):
    target = tmp_path / 'bad.wav'
    class Process:
        returncode = 0
        def communicate(self, input=None, timeout=None): target.write_bytes(b'not audio')
        def poll(self): return 0
    monkeypatch.setattr(voice.subprocess, 'Popen', lambda *a, **kw: Process())
    with pytest.raises(RuntimeError, match='WAV'):
        voice.voice_provider(settings).synthesize('text', 'en-us', target, '', 1, lambda: None)
    assert not target.exists()


def test_piper_rejects_oversized_output_and_cleans_it(settings, monkeypatch, tmp_path):
    target=tmp_path/'too-large.wav'
    class Process:
        returncode=0
        def communicate(self,input=None,timeout=None): target.write_bytes(wav_data())
        def poll(self): return 0
    monkeypatch.setattr(voice,'MAX_BYTES',64)
    monkeypatch.setattr(voice.subprocess,'Popen',lambda *args,**kwargs:Process())
    with pytest.raises(RuntimeError,match='more than 25 MB'):
        voice.voice_provider(settings).synthesize('text','en-us',target,'',1,lambda:None)
    assert not target.exists()


def test_piper_job_persists_snapshot_without_exposing_it(client, settings):
    from backend.database.db import Session
    from backend.models import Job
    novel = client.post('/api/novels', json={'title': 'Piper snapshots'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'number': 1, 'title': 'One', 'text': 'The moon rose.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    response = client.post(f"/api/chapters/{chapter['id']}/jobs", json={'max_images': 1})
    assert response.status_code == 202, response.text
    assert 'voice_config' not in response.json()
    with Session() as db:
        snapshot = voice.VoiceSettings.model_validate_json(db.get(Job, response.json()['id']).voice_config)
        assert snapshot == settings
    assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code == 200


@pytest.mark.parametrize('changed', ['executable', 'config'])
def test_piper_refuses_changed_executable_or_model_config(settings, monkeypatch, tmp_path, changed):
    from pathlib import Path
    path = (Path(settings.piper_executable) if changed == 'executable'
            else Path(settings.piper_models['en-us']['path'] + '.json'))
    path.write_bytes(b'changed')
    monkeypatch.setattr(voice.subprocess, 'Popen', lambda *a, **kw: pytest.fail('must not start'))
    with pytest.raises(RuntimeError, match='changed'):
        voice.voice_provider(settings).synthesize('text', 'en-us', tmp_path / 'out.wav', '', 1, lambda: None)


def test_piper_deduplicates_hashing_shared_models(settings, monkeypatch):
    mapping = {key: '0.onnx' for key in media.VOICES}
    monkeypatch.setenv('PIPER_VOICE_MAP', json.dumps(mapping))
    hashed = []
    original = voice.file_hash
    def record(path):
        hashed.append(path.name)
        return original(path)
    monkeypatch.setattr(voice, 'file_hash', record)
    actual = voice.configured_voice_settings()
    assert len({model['hash'] for model in actual.piper_models.values()}) == 1
    assert hashed.count('0.onnx') == 1
    assert hashed.count('0.onnx.json') == 1


def test_piper_configuration_has_actionable_non_sensitive_errors(settings, monkeypatch):
    monkeypatch.setenv('PIPER_VOICE_MAP', '{broken')
    with pytest.raises(ValueError, match='JSON object'):
        voice.configured_voice_settings()
    monkeypatch.setenv('PIPER_EXECUTABLE', '/nonexistent/private/path')
    with pytest.raises(ValueError, match='executable not found') as exc:
        voice.configured_voice_settings()
    assert '/nonexistent/private/path' not in str(exc.value)


def test_piper_revision_is_snapshotted_and_prevents_changed_engine(settings, monkeypatch, tmp_path):
    monkeypatch.setenv('PIPER_ENGINE_REVISION', 'build-a')
    first = voice.configured_voice_settings()
    assert first.piper_engine_revision == 'build-a'
    monkeypatch.setenv('PIPER_ENGINE_REVISION', 'build-b')
    second = voice.configured_voice_settings()
    assert first.model_dump_json() != second.model_dump_json()
    monkeypatch.setattr(voice.subprocess, 'Popen', lambda *a, **kw: pytest.fail('must not start'))
    with pytest.raises(RuntimeError, match='engine revision changed'):
        voice.voice_provider(first).synthesize('text', 'en-us', tmp_path / 'out.wav', '', 1, lambda: None)


def test_legacy_piper_snapshot_accepts_missing_revision(settings, monkeypatch):
    monkeypatch.delenv('PIPER_ENGINE_REVISION', raising=False)
    snapshot = settings.model_dump()
    snapshot.pop('piper_engine_revision')
    assert voice.VoiceSettings.model_validate(snapshot).piper_engine_revision == ''


def test_settings_revision_works_for_preview_and_detects_later_change(client, settings, monkeypatch, tmp_path):
    from pathlib import Path
    from backend.jobs.worker import current_piper_revision

    class Process:
        returncode = 0
        def __init__(self, command, **kwargs): self.output = Path(command[command.index('--output_file') + 1])
        def communicate(self, input=None, timeout=None): self.output.write_bytes(wav_data())
        def poll(self): return 0
    monkeypatch.setattr(voice.subprocess, 'Popen', Process)
    monkeypatch.setenv('PIPER_ENGINE_REVISION', 'environment-revision')
    endpoint = '/api/providers/preferences'
    try:
        assert client.put(endpoint, json={'voice':'piper','local_config':{'piper_engine_revision':'settings-a'}}).status_code == 200
        saved = voice.configured_voice_settings('piper', {'piper_engine_revision':'settings-a'})
        assert current_piper_revision() == 'settings-a'
        novel = client.post('/api/novels', json={'title':'Piper revision preview'}).json()
        chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'number':1,'title':'One','text':'“Run,” Mira said.'}).json()
        assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
        character = client.get(f"/api/novels/{novel['id']}/characters").json()[0]
        assert client.get(f"/api/characters/{character['id']}/voice-preview").status_code == 200
        voice.voice_provider(saved, current_piper_revision).synthesize('text','en-us',tmp_path/'saved.wav','',1,lambda: None)
        assert client.put(endpoint, json={'voice':'piper','local_config':{'piper_engine_revision':'settings-b'}}).status_code == 200
        with pytest.raises(RuntimeError, match='engine revision changed'):
            voice.voice_provider(saved, current_piper_revision).synthesize('text','en-us',tmp_path/'out.wav','',1,lambda: None)
    finally:
        assert client.put(endpoint, json={}).status_code == 200


def test_piper_wrapper_forwards_stdin_and_arguments_to_installed_cli(tmp_path):
    import os
    import subprocess
    from pathlib import Path
    if os.name == 'nt': pytest.skip('The optional container launcher is a POSIX shell script')
    root=Path(__file__).resolve().parents[2]
    launcher=(root/'backend'/'piper-cli').read_text()
    assert 'exec /opt/piper/bin/piper "$@"' in launcher
    assert 'test -x /opt/piper/bin/piper' in (root/'backend'/'Dockerfile').read_text()
    fake=tmp_path/'piper'
    fake.write_text('#!/bin/sh\nprintf "argument:%s\\n" "$1"\ncat\n');fake.chmod(0o755)
    wrapper=tmp_path/'launcher';wrapper.write_text(launcher.replace('/opt/piper/bin/piper',str(fake)));wrapper.chmod(0o755)
    result=subprocess.run([str(wrapper),'--test-argument'],input='fictional input',text=True,capture_output=True,check=True,env={'PATH':os.defpath})
    assert result.stdout=='argument:--test-argument\nfictional input'
