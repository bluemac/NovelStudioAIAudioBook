"""Render the bundled original story using bundled art and local synthesized audio.

Run from any directory with the project venv active. This uses a temporary
database and mock Director, never a paid provider or the user's library.
"""
import argparse
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

def synthesize(path: Path, *, bell: bool = False) -> None:
    """Write a quiet original sine-wave score or a short bell effect."""
    sample_rate = 22050
    seconds = 2 if bell else 16
    chords = ((146.83, 174.61, 220.0), (116.54, 146.83, 174.61),
              (130.81, 164.81, 196.0), (110.0, 146.83, 174.61))
    frames = bytearray()
    for i in range(sample_rate * seconds):
        t = i / sample_rate
        if bell:
            value = (math.sin(2 * math.pi * 440 * t) + .35 * math.sin(2 * math.pi * 880 * t)) * math.exp(-2.2 * t) * .18
        else:
            local = t % 4
            envelope = min(1.0, local / .7, (4 - local) / .7)
            chord = chords[min(int(t // 4), 3)]
            value = sum(math.sin(2 * math.pi * frequency * t) for frequency in chord) * .035 * envelope
        frames += struct.pack('<h', round(value * 32767))
    with wave.open(str(path), 'wb') as wav:
        wav.setparams((1, 2, sample_rate, 0, 'NONE', 'not compressed'))
        wav.writeframes(frames)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=PROJECT / 'sample' / 'sample-cinematic-art.mp4')
    parser.add_argument('--force', action='store_true', help='Replace the specified output file')
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    if output.exists() and not args.force: parser.error(f'{output} already exists; use --force to replace it')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='novelstudio-sample-') as storage:
        os.environ['NOVELSTUDIO_STORAGE'] = storage
        os.environ['IMAGE_PROVIDER'] = 'mock'
        os.environ['DIRECTOR_PROVIDER'] = 'mock'
        os.environ.pop('DATABASE_URL', None)
        from alembic import command
        from alembic.config import Config
        from fastapi.testclient import TestClient
        from backend.api.main import app
        from backend.jobs.worker import FFMPEG, claim, execute
        config = Config(str(PROJECT / 'backend' / 'alembic.ini'))
        config.set_main_option('script_location', str(PROJECT / 'backend' / 'database' / 'migrations'))
        config.set_main_option('prepend_sys_path', str(PROJECT))
        command.upgrade(config, 'head')
        music, bell = Path(storage) / 'score.wav', Path(storage) / 'bell.wav'
        synthesize(music); synthesize(bell, bell=True)
        def checked(response):
            response.raise_for_status()
            return response.json()
        with TestClient(app) as client:
            novel = checked(client.post('/api/novels', json={'title':'The Lantern at World’s End'}))
            novel_id = novel['id']
            text = (PROJECT / 'sample' / 'the-lantern-at-worlds-end.txt').read_text(encoding='utf-8')
            chapter = checked(client.post(f'/api/novels/{novel_id}/chapters', json={'title':'The Lantern at World’s End', 'number':1, 'text':text}))
            images = []
            for filename, name in [('lantern-bridge.png','The bridge'), ('dragon-dawn.png','The dragon rises')]:
                with (PROJECT / 'sample' / 'illustrations' / filename).open('rb') as image:
                    images.append(checked(client.post(f'/api/novels/{novel_id}/images', data={'name':name}, files={'file':(filename,image,'image/png')})))
            with music.open('rb') as audio:
                checked(client.post(f'/api/novels/{novel_id}/music', files={'file':('score.wav',audio,'audio/wav')}))
            with bell.open('rb') as audio:
                bell_asset = checked(client.post(f'/api/novels/{novel_id}/sounds', data={'name':'Synthesized bell'}, files={'file':('bell.wav',audio,'audio/wav')}))
            plan = checked(client.post(f"/api/chapters/{chapter['id']}/analyze"))
            for index, scene in enumerate(plan['scenes']):
                scene['image_asset_id'] = images[0 if index < 3 else 1]['id']
                scene['camera'] = ('slow zoom','pan right','pan left','zoom out','slow zoom')[index % 5]
                if index >= 3: scene['visual_effects'] = ['particles']
            if len(plan['scenes']) > 3:
                plan['scenes'][3]['sound_cues'] = [{'asset_id':bell_asset['id'], 'offset':0.1, 'volume':0.4}]
            checked(client.put(f"/api/chapters/{chapter['id']}/plan", json=plan))
            job = checked(client.post(f"/api/chapters/{chapter['id']}/jobs", json={'resolution':'720p', 'max_images':0, 'music_volume':0.5}))
            if claim() != job['id']: raise RuntimeError('Could not claim the sample job')
            execute(job['id'])
            result = checked(client.get(f"/api/jobs/{job['id']}"))
            if result['status'] != 'completed': raise RuntimeError(result['error'])
            # The worker uses a fast intermediate encode; compress the bundled
            # demonstration for convenient distribution without changing audio.
            compressed = Path(storage) / 'sample-delivery.mp4'
            subprocess.run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(Path(storage) / result['output']),
                            '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '25', '-c:a', 'copy',
                            '-movflags', '+faststart', str(compressed)], check=True)
            shutil.copyfile(compressed, output)
            print(f"Rendered {output}; {result['images_attempted']} image-generation attempts")

if __name__ == '__main__': main()
