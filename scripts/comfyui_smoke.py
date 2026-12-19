#!/usr/bin/env python3
"""Render a tiny local test episode against an explicitly configured ComfyUI.

Only local ComfyUI URLs are permitted by the provider. This script uses a
separate temporary database, never an existing library or a paid provider.
"""
import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New MP4 output path')
    parser.add_argument('--sample', action='store_true', help='Use the bundled original story and reuse one generated image across scenes')
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    if output.exists(): parser.error('Output already exists; choose a new path')
    if not os.environ.get('COMFYUI_CHECKPOINT', '').strip(): parser.error('Set COMFYUI_CHECKPOINT to an installed local checkpoint')
    if not output.parent.is_dir(): parser.error('Output parent directory must already exist')
    os.environ['IMAGE_PROVIDER'] = 'comfyui'
    os.environ['DIRECTOR_PROVIDER'] = 'mock'
    os.environ.pop('DATABASE_URL', None)
    with tempfile.TemporaryDirectory(prefix='novelstudio-live-image-') as storage:
        os.environ['NOVELSTUDIO_STORAGE'] = storage
        from alembic import command
        from alembic.config import Config
        from fastapi.testclient import TestClient
        from backend.api.main import app
        from backend.jobs.worker import claim, execute
        from backend.providers.image import configured_image_settings
        settings = configured_image_settings()
        print(f'Testing local ComfyUI checkpoint with {settings.width}x{settings.height}, {settings.steps} steps.', flush=True)
        config = Config(str(PROJECT / 'backend' / 'alembic.ini'))
        config.set_main_option('script_location', str(PROJECT / 'backend' / 'database' / 'migrations'))
        config.set_main_option('prepend_sys_path', str(PROJECT))
        command.upgrade(config, 'head')
        def checked(response):
            response.raise_for_status()
            return response.json()
        with TestClient(app) as client:
            novel = checked(client.post('/api/novels', json={'title':'ComfyUI smoke test'}))
            chapter_text = ((PROJECT / 'sample' / 'the-lantern-at-worlds-end.txt').read_text(encoding='utf-8')
                            if args.sample else 'A lantern glowed beside the ancient gate.')
            chapter = checked(client.post(f"/api/novels/{novel['id']}/chapters", json={
                'title':'The lantern', 'number':1, 'text':chapter_text}))
            plan = checked(client.post(f"/api/chapters/{chapter['id']}/analyze"))
            for scene in plan['scenes']:
                scene['visual_prompt'] = 'cinematic anime fantasy, a glowing lantern beside an ancient stone gate, dusk'
            checked(client.put(f"/api/chapters/{chapter['id']}/plan", json=plan))
            job = checked(client.post(f"/api/chapters/{chapter['id']}/jobs", json={'resolution':'preview', 'max_images':1}))
            if claim() != job['id']: raise RuntimeError('Could not claim the local test job')
            execute(job['id'])
            result = checked(client.get(f"/api/jobs/{job['id']}"))
            if result['status'] != 'completed': raise RuntimeError(f"Render failed: {result['error']}")
            if result['images_attempted'] != 1: raise RuntimeError('Expected exactly one ComfyUI image-generation attempt')
            with output.open('xb') as destination, (Path(storage) / result['output']).open('rb') as source:
                shutil.copyfileobj(source, destination)
            print(f'Rendered {output} with a live ComfyUI image and local speech.', flush=True)
            print('The Director and soundtrack are placeholders; inspect the MP4 for image quality and timing.', flush=True)


if __name__ == '__main__':
    try: main()
    except Exception as exc:
        print(f'ComfyUI smoke test failed: {exc}', file=sys.stderr)
        sys.exit(1)
