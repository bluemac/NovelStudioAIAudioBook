#!/usr/bin/env python3
"""Run an isolated, free-provider Compose render and persistence smoke test."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
API = 'http://127.0.0.1:8000/api'


def available_port():
    # Ask the OS for an ephemeral loopback port rather than displacing a user's service.
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def request(path, body=None, base=None):
    if base is None: base = API
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, headers={'Content-Type':'application/json'} if data else {})
    with urllib.request.urlopen(req, timeout=10) as response:
        return response.read()


def json_request(path, body=None):
    return json.loads(request(path, body))


def wait_for(predicate, seconds, label):
    deadline = time.monotonic() + seconds
    last_error = None
    while time.monotonic() < deadline:
        try:
            result = predicate()
            if result: return result
        except (OSError, urllib.error.URLError, ValueError) as exc:
            last_error = exc
        time.sleep(1)
    raise RuntimeError(f'Timed out waiting for {label}: {last_error or "no result"}')


def main():
    if not shutil.which('docker'):
        raise RuntimeError('Docker is not installed or not on PATH')
    subprocess.run(['docker', 'info'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    global API
    api_port, frontend_port = available_port(), available_port()
    while frontend_port == api_port: frontend_port = available_port()
    API = f'http://127.0.0.1:{api_port}/api'
    env = os.environ.copy()
    env.update({'NOVELSTUDIO_API_PORT': str(api_port), 'NOVELSTUDIO_FRONTEND_PORT': str(frontend_port),
                'DIRECTOR_PROVIDER':'mock', 'CONTINUITY_PROVIDER':'mock', 'IMAGE_PROVIDER':'mock', 'OPENAI_API_KEY':'', 'RUNPOD_API_KEY':'',
                'OPENAI_IMAGE_MODEL':'', 'OPENAI_IMAGE_MAX_COST_USD':'', 'MONTHLY_BUDGET_USD':''})
    project = 'novelstudio-smoke-' + uuid.uuid4().hex[:10]
    with tempfile.TemporaryDirectory(prefix='novelstudio-compose-') as folder:
        env_file = Path(folder) / 'empty.env'
        env_file.write_text('')
        base = ['docker', 'compose', '--project-name', project, '--env-file', str(env_file), '-f', str(ROOT / 'docker-compose.yml')]
        def compose(*args, **kwargs):
            return subprocess.run(base + list(args), cwd=ROOT, env=env, check=True, **kwargs)
        try:
            compose('up', '--build', '-d')
            wait_for(lambda: json_request('/health')['status'] == 'ok', 120, 'API')
            wait_for(lambda: b'<html' in request('/', base=f'http://127.0.0.1:{frontend_port}').lower(), 120, 'frontend')
            novel = json_request('/novels', {'title':'Compose smoke test'})
            chapter = json_request(f"/novels/{novel['id']}/chapters", {'title':'A lantern', 'number':1, 'text':'“We are home,” Mira said.'})
            plan = json_request(f"/chapters/{chapter['id']}/analyze", {})
            assert plan['scenes'] and plan['scenes'][0]['segments']
            job = json_request(f"/chapters/{chapter['id']}/jobs", {'resolution':'preview', 'max_images':1})
            def finished():
                status = json_request(f"/jobs/{job['id']}")
                if status['status'] in ('failed', 'cancelled'): raise RuntimeError(f"Render {status['status']}: {status['error']}")
                return status if status['status'] == 'completed' else None
            wait_for(finished, 300, 'episode render')
            video = request(f"/jobs/{job['id']}/files/mp4")
            if b'ftyp' not in video[:32]: raise RuntimeError('Export is not an MP4 file')
            frontend_api = f'http://127.0.0.1:{frontend_port}/api'
            preview = request(f"/jobs/{job['id']}/files/mp4", base=frontend_api)
            if b'ftyp' not in preview[:32]: raise RuntimeError('Video preview through the frontend proxy is unavailable')
            mp3 = request(f"/jobs/{job['id']}/files/mp3", base=frontend_api)
            if not mp3.startswith(b'ID3') and not (len(mp3) > 1 and mp3[0] == 255 and mp3[1] & 224 == 224):
                raise RuntimeError('Audio export is not an MP3 file')
            srt = request(f"/jobs/{job['id']}/files/srt", base=frontend_api).decode('utf-8')
            if '-->' not in srt or 'home' not in srt.lower(): raise RuntimeError('Subtitle export does not contain the rendered speech')
            streams = compose('exec', '-T', 'api', 'ffprobe', '-v', 'error', '-show_entries', 'stream=codec_name,codec_type', '-of', 'json', f"/data/episodes/{job['id']}/episode.mp4", capture_output=True, text=True)
            codecs = {(entry['codec_type'], entry['codec_name']) for entry in json.loads(streams.stdout)['streams']}
            if not {('video', 'h264'), ('audio', 'aac')} <= codecs: raise RuntimeError(f'Unexpected output streams: {codecs}')
            compose('exec', '-T', 'api', 'ffmpeg', '-v', 'error', '-i', f"/data/episodes/{job['id']}/episode.mp4", '-f', 'null', '-', stdout=subprocess.DEVNULL)
            compose('stop')
            compose('up', '-d')
            wait_for(lambda: json_request('/health')['status'] == 'ok', 120, 'API restart')
            if json_request(f"/jobs/{job['id']}")['status'] != 'completed': raise RuntimeError('Job did not persist across restart')
            if not any(item['id'] == novel['id'] for item in json_request('/novels')): raise RuntimeError('Novel did not persist across restart')
            if b'ftyp' not in request(f"/jobs/{job['id']}/files/mp4", base=frontend_api)[:32]: raise RuntimeError('Episode file did not persist across restart')
            print('PASS: Compose started, rendered a playable H.264/AAC MP4, exported MP3 and SRT through the frontend proxy, and retained the novel, job, and episode across restart.')
            print('The test used mock images and local speech; it does not verify a live AI provider.')
        finally:
            # This project name is random and dedicated to the test; do not touch user volumes.
            subprocess.run(base + ['down', '--volumes', '--remove-orphans'], cwd=ROOT, env=env, check=False)


if __name__ == '__main__':
    try: main()
    except (RuntimeError, subprocess.SubprocessError, OSError) as exc:
        print(f'Compose smoke test failed: {exc}', file=sys.stderr)
        sys.exit(1)
