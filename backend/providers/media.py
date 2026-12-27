"""Offline provider: synthesized speech and locally drawn placeholder illustrations."""
import hashlib
import os
import shutil
import subprocess
import time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

VOICES = ['en-us', 'en-sc', 'en-westindies', 'en-uk-north', 'en-uk-rp', 'en']
def voice_for(name):
    return VOICES[int(hashlib.sha256(name.encode()).hexdigest(), 16) % len(VOICES)]
def _speech_process(command, text, check_cancel):
    """Run a local speech step with bounded time and cooperative cancellation."""
    check_cancel()
    process = subprocess.Popen(command, stdin=subprocess.PIPE if text is not None else subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
    try:
        start = time.monotonic()
        while True:
            try:
                process.communicate(input=text, timeout=1)
                break
            except subprocess.TimeoutExpired:
                text = None
                check_cancel()
                if time.monotonic() - start > 600: raise RuntimeError('Local speech generation timed out')
        if process.returncode: raise RuntimeError('Local speech generation failed')
    finally:
        if process.poll() is None:
            process.kill()
        process.communicate()

def speech(text: str, voice: str, output: Path, emotion: str = 'neutral', speed: float = 1.0, check_cancel=lambda: None):
    # Control local engines directly; never insert delivery instructions into dialogue.
    delivery = {
        'anger': (170, 68, 150), 'angry': (170, 68, 150),
        'fear': (175, 68, 100), 'sadness': (125, 38, 85), 'sad': (125, 38, 85),
        'excitement': (180, 70, 125), 'confidence': (150, 48, 120),
        'whispering': (125, 42, 45), 'whisper': (125, 42, 45),
        'shouting': (170, 65, 180), 'shout': (170, 65, 180),
        'suspense': (125, 40, 80), 'exhaustion': (115, 36, 75),
    }
    rate, pitch, amplitude = delivery.get(emotion.strip().lower(), (150, 50, 100))
    rate = max(80, min(450, round(rate * speed)))
    if shutil.which('espeak-ng'):
        try:
            _speech_process(['espeak-ng', '-v', voice, '-s', str(rate), '-p', str(pitch), '-a', str(amplitude), '-w', str(output), '--stdin'], text, check_cancel)
        except BaseException:
            output.unlink(missing_ok=True); raise
    elif shutil.which('say'):
        # macOS exposes speaking rate here; pitch and volume are not simulated.
        import tempfile
        tmp = output.with_suffix('.aiff')
        text_path = None
        mac_voices = {'en-us': 'Samantha', 'en-sc': 'Daniel', 'en-westindies': 'Kathy', 'en-uk-north': 'Fred', 'en-uk-rp': 'Albert', 'en': 'Ralph'}
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.txt', delete=False) as text_file:
                text_path = Path(text_file.name); text_file.write(text)
            _speech_process(['say', '-v', mac_voices.get(voice, 'Samantha'), '-r', str(rate), '-o', str(tmp), '-f', str(text_path)], None, check_cancel)
            from ..services.references.video_frames import ffmpeg_binary
            _speech_process([ffmpeg_binary(), '-y', '-i', str(tmp), str(output)], None, check_cancel)
        except BaseException:
            output.unlink(missing_ok=True); raise
        finally:
            tmp.unlink(missing_ok=True)
            if text_path: text_path.unlink(missing_ok=True)
    else: raise RuntimeError('Install espeak-ng (or macOS say) for offline speech.')
def image(prompt: str, output: Path):
    seed = hashlib.sha256(prompt.encode()).digest()
    im = Image.new('RGB', (1280, 720), (12+seed[0]//5, 14+seed[1]//6, 35+seed[2]//5))
    draw = ImageDraw.Draw(im)
    for i in range(20):
        x = (seed[i % len(seed)] * 13 + i * 123) % 1280
        y = (seed[(i+5) % len(seed)] * 7 + i * 71) % 600
        draw.ellipse((x,y,x+3,y+3), fill=(170,180,205))
    draw.polygon([(0,650),(240,350),(420,560),(710,280),(1010,570),(1190,400),(1280,570),(1280,720),(0,720)], fill=(18,25,45))
    draw.rectangle((0,615,1280,720), fill=(10,14,28))
    draw.text((40,650), 'NOVELSTUDIO  /  OFFLINE STORYBOARD', fill=(194,199,217))
    im.save(output)

def particle_overlay(output: Path):
    """Create a transparent local overlay; FFmpeg supplies the motion."""
    import random
    from PIL import ImageFilter
    randomizer = random.Random(4077)
    layer = Image.new('RGBA', (1280,720), (0,0,0,0))
    dots = ImageDraw.Draw(layer)
    for _ in range(110):
        x, y = randomizer.randrange(1280), randomizer.randrange(720)
        radius = randomizer.choice((1,1,2,3))
        dots.ellipse((x-radius,y-radius,x+radius,y+radius), fill=(255,215,145,randomizer.randrange(80,190)))
    glow = layer.filter(ImageFilter.GaussianBlur(5))
    Image.alpha_composite(glow, layer).save(output)
