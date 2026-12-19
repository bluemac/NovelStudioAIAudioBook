import copy
import shutil

import pytest

from backend.database.db import Session
from backend.jobs import worker
from backend.models import Job


def test_visual_crossfade_renders_with_original_speech_timing(client):
    if not (shutil.which(worker.FFMPEG) and shutil.which(worker.FFPROBE) and (shutil.which('espeak-ng') or shutil.which('say'))):
        pytest.skip('FFmpeg, FFprobe and a local speech engine are required')
    novel = client.post('/api/novels', json={'title': 'Crossfade'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'title': 'One', 'number': 1, 'text': 'The lantern glowed.'}).json()
    plan = client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    second = copy.deepcopy(plan['scenes'][0])
    second['id'] = 'second'
    second.pop('timeline_id', None)
    for segment in second['segments']:
        segment.pop('id', None)
        segment['text'] = 'The dragon woke.'
    plan['scenes'][0]['target_duration'] = 3
    plan['scenes'][0]['visual_crossfade_to_next'] = .5
    second['target_duration'] = 3
    plan['scenes'].append(second)
    assert client.put(f"/api/chapters/{chapter['id']}/plan", json=plan).status_code == 200
    job = client.post(f"/api/chapters/{chapter['id']}/jobs", json={'resolution': 'preview'}).json()
    with Session() as db:
        record = db.get(Job, job['id']); record.status = 'running'; db.commit()
    worker.execute(job['id'])
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert done['status'] == 'completed', done['error']
    timeline = client.get(f"/api/jobs/{job['id']}/timeline").json()
    first, second = timeline['scenes']
    assert second['start'] == pytest.approx(first['duration'])
    assert second['speech'][0]['start'] == pytest.approx(second['start'])
    episode = worker.ROOT / 'episodes' / str(job['id']) / 'episode.mp4'
    assert worker.duration(episode) == pytest.approx(timeline['duration'], abs=.15)
    subtitles = client.get(f"/api/jobs/{job['id']}/files/srt").text
    assert 'The dragon woke.' in subtitles
    assert worker.stamp(second['speech'][0]['start']) in subtitles
    import subprocess, json
    streams = json.loads(subprocess.run([worker.FFPROBE, '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'json', str(episode)], capture_output=True, text=True, check=True).stdout)['streams']
    assert {'audio', 'video'} <= {stream['codec_type'] for stream in streams}
    plan['scenes'][0]['visual_crossfade_to_next'] = .01
    assert client.put(f"/api/chapters/{chapter['id']}/plan", json=plan).status_code == 422
