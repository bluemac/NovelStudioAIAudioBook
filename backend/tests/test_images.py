import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError
from backend.providers.image import ComfyUIImageProvider, ImageSettings

class FakeComfy(BaseHTTPRequestHandler):
    prompt = None
    image = None
    def log_message(self, *args): pass
    def do_POST(self):
        assert self.path == '/prompt'
        type(self).prompt = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.respond(json.dumps({'prompt_id':'test-1'}).encode(), 'application/json')
    def do_GET(self):
        if self.path == '/history/test-1':
            body = {'test-1': {'status': {'completed': True}, 'outputs': {'7': {'images': [{'filename':'test.png','subfolder':'','type':'output'}]}}}}
            self.respond(json.dumps(body).encode(), 'application/json')
        elif self.path.startswith('/view?'):
            self.respond(type(self).image, 'image/png')
        else:
            self.send_error(404)
    def respond(self, data, content_type):
        self.send_response(200); self.send_header('Content-Type',content_type); self.end_headers(); self.wfile.write(data)

def test_comfyui_local_http_contract_and_image_output(tmp_path):
    buffer = io.BytesIO(); Image.new('RGB',(16,16),'purple').save(buffer,format='PNG')
    FakeComfy.image = buffer.getvalue()
    server = ThreadingHTTPServer(('127.0.0.1', 0), FakeComfy)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        config = ImageSettings(provider='comfyui', url=f'http://127.0.0.1:{server.server_port}', checkpoint='fantasy.safetensors')
        output = tmp_path / 'result.png'
        ComfyUIImageProvider(config).generate('a silver dragon', output, lambda: None)
        with Image.open(output) as image: assert image.size == (16,16)
        workflow = FakeComfy.prompt['prompt']
        assert workflow['1']['inputs']['ckpt_name'] == 'fantasy.safetensors'
        assert workflow['2']['inputs']['text'] == 'a silver dragon'
        assert {node['class_type'] for node in workflow.values()} == {'CheckpointLoaderSimple','CLIPTextEncode','EmptyLatentImage','KSampler','VAEDecode','SaveImage'}
    finally:
        server.shutdown(); server.server_close(); thread.join()

def test_cache_keys_include_provider_and_checkpoint():
    mock = ImageSettings()
    comfy = ImageSettings(provider='comfyui', url='http://localhost:8188', checkpoint='a.safetensors')
    other = comfy.model_copy(update={'checkpoint':'b.safetensors'})
    assert len({x.cache_key('same prompt') for x in (mock, comfy, other)}) == 3

def test_regeneration_changes_seed_without_changing_prompt():
    original = ImageSettings(provider='comfyui', url='http://localhost:8188', checkpoint='a.safetensors')
    variation = original.model_copy(update={'seed_variant': 42})
    first = ComfyUIImageProvider(original).workflow('a silver dragon')
    second = ComfyUIImageProvider(variation).workflow('a silver dragon')
    assert first['2']['inputs']['text'] == second['2']['inputs']['text'] == 'a silver dragon'
    assert first['5']['inputs']['seed'] != second['5']['inputs']['seed']
    assert original.cache_key('a silver dragon') != variation.cache_key('a silver dragon')
    assert variation.cache_key('a silver dragon') == ImageSettings.model_validate(variation.model_dump()).cache_key('a silver dragon')

def test_comfy_rejects_remote_urls_and_missing_checkpoint():
    for url in ('https://example.com','http://example.com','http://user:secret@localhost:8188','http://localhost:8188/path'):
        with pytest.raises(ValidationError): ImageSettings(provider='comfyui',url=url,checkpoint='x')
    with pytest.raises(ValidationError): ImageSettings(provider='comfyui',url='http://localhost:8188')

def test_comfy_history_retries_only_transient_reads(monkeypatch):
    import httpx
    from backend.providers.image import read_history
    sleeps = []; calls = []
    def handler(request):
        calls.append(str(request.url))
        if len(calls) < 3: raise httpx.ReadTimeout('waiting',request=request)
        return httpx.Response(200, json={'ok': True})
    monkeypatch.setattr('backend.providers.image.time.sleep', sleeps.append)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert read_history(client, 'http://localhost/history/id', lambda: None) == {'ok': True}
    assert len(calls) == 3 and sleeps == [1,2]


def test_comfyui_dimensions_and_steps_are_configurable_and_validated(monkeypatch):
    from backend.providers.image import configured_image_settings
    monkeypatch.setenv('IMAGE_PROVIDER', 'comfyui')
    monkeypatch.setenv('COMFYUI_CHECKPOINT', 'local.safetensors')
    monkeypatch.setenv('COMFYUI_WIDTH', '320')
    monkeypatch.setenv('COMFYUI_HEIGHT', '256')
    monkeypatch.setenv('COMFYUI_STEPS', '6')
    settings = configured_image_settings()
    assert (settings.width, settings.height, settings.steps) == (320, 256, 6)
    workflow = ComfyUIImageProvider(settings).workflow('A lantern')
    assert workflow['4']['inputs']['width'] == 320
    assert workflow['5']['inputs']['steps'] == 6
    monkeypatch.setenv('COMFYUI_WIDTH', '319')
    with pytest.raises(ValidationError): configured_image_settings()


def test_comfy_smoke_script_against_simulated_local_server(tmp_path):
    import os
    import shutil
    import subprocess
    import sys
    from backend.jobs import worker
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe, and a local speech engine are required')
    buffer = io.BytesIO(); Image.new('RGB',(64,64),'purple').save(buffer,format='PNG')
    FakeComfy.image = buffer.getvalue()
    server = ThreadingHTTPServer(('127.0.0.1', 0), FakeComfy)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    output = tmp_path / 'episode.mp4'
    try:
        env = dict(os.environ, COMFYUI_URL=f'http://127.0.0.1:{server.server_port}', COMFYUI_CHECKPOINT='test.safetensors', COMFYUI_WIDTH='256', COMFYUI_HEIGHT='256', COMFYUI_STEPS='2')
        script = Path(__file__).resolve().parents[2] / 'scripts' / 'comfyui_smoke.py'
        result = subprocess.run([sys.executable, str(script), '--output', str(output)], env=env, capture_output=True, text=True, timeout=90)
        assert result.returncode == 0, result.stderr
        assert output.read_bytes()[4:8] == b'ftyp'
        assert FakeComfy.prompt['prompt']['4']['inputs']['width'] == 256
    finally:
        server.shutdown(); server.server_close(); thread.join()
