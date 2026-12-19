import shutil
import subprocess
import pytest
from backend.jobs.worker import FFMPEG
from backend.services.animation import camera_filter

@pytest.mark.parametrize('camera', ['static', 'pan left', 'pan right', 'zoom out', 'camera shake', 'slow zoom'])
def test_camera_filters_are_accepted_by_ffmpeg(camera):
    if not shutil.which(FFMPEG): pytest.skip('FFmpeg is required')
    result = subprocess.run([FFMPEG,'-v','error','-f','lavfi','-i','testsrc=size=640x360:rate=24',
        '-vf',camera_filter(camera,640,360,1),'-frames:v','3','-f','null','-'],capture_output=True,text=True)
    assert result.returncode == 0, result.stderr


def test_fade_transition_changes_pixels_without_changing_frame_count():
    from backend.services.animation import transition_filter
    if not shutil.which(FFMPEG): pytest.skip('FFmpeg is required')
    result = subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'color=white:size=16x16:rate=10:d=2',
        '-vf', transition_filter('fade', 2), '-pix_fmt', 'gray', '-f', 'rawvideo', '-'], capture_output=True)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    frame_size = 16 * 16
    assert len(result.stdout) == 20 * frame_size
    frames = [result.stdout[i:i+frame_size] for i in range(0, len(result.stdout), frame_size)]
    assert sum(frames[0]) < sum(frames[10]) / 10
    assert sum(frames[-1]) < sum(frames[10])


def test_visual_crossfade_blends_pixels_without_changing_scene_boundaries(tmp_path):
    from backend.services.animation import visual_crossfade_graph
    if not shutil.which(FFMPEG): pytest.skip('FFmpeg is required')
    graph = visual_crossfade_graph([2, 2, 2], [.5, 0])
    result = subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo',
        '-f', 'lavfi', '-i', 'color=red:s=160x90:r=24:d=2',
        '-f', 'lavfi', '-i', 'color=blue:s=160x90:r=24:d=2',
        '-f', 'lavfi', '-i', 'color=green:s=160x90:r=24:d=2',
        '-filter_complex', graph, '-map', '[outv]', '-t', '6', '-pix_fmt', 'rgb24',
        '-f', 'rawvideo', '-'], capture_output=True)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    size = 160 * 90 * 3
    assert len(result.stdout) == 144 * size
    def pixel(seconds):
        offset = round(seconds * 24) * size + (45 * 160 + 80) * 3
        return result.stdout[offset:offset+3]
    red, _, blue = pixel(1.75)
    assert red > 60 and blue > 60  # both scenes contribute during the blend
    assert pixel(2.5)[2] > 200  # next scene begins at its original boundary
    assert pixel(4.5)[1] > 90  # mixed cut/crossfade boundaries work together
    with pytest.raises(ValueError, match='exceeds its measured duration'):
        visual_crossfade_graph([1, 2], [1.5])
