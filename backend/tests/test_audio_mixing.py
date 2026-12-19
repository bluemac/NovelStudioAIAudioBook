import math
import shutil
import struct
import subprocess

import pytest
from backend.jobs.worker import FFMPEG
from backend.services.audio_mixing import music_mix_filter


def test_ducking_reduces_music_under_foreground():
    if not shutil.which(FFMPEG): pytest.skip('FFmpeg is required')
    def music_amplitude(ratio):
        # Different frequencies let us measure the music component independently
        # of the foreground in the actual mixed PCM output.
        graph = music_mix_filter(0.5, ratio, 'alimiter=limit=0.90:level=0:latency=1')
        result = subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=44100:duration=2',
            '-f', 'lavfi', '-i', 'sine=frequency=110:sample_rate=44100:duration=2',
            '-filter_complex', graph, '-map', '[a]', '-ac', '1', '-f', 'f32le', '-'], capture_output=True, check=True)
        samples = struct.unpack('<' + 'f' * (len(result.stdout) // 4), result.stdout)
        start, end = 44100, min(len(samples), 88200)
        return abs(sum(samples[i] * math.sin(2 * math.pi * 110 * i / 44100) for i in range(start, end))) / (end-start)
    assert music_amplitude(8) < music_amplitude(1) * .7
