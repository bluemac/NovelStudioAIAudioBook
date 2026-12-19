"""Small deterministic, procedural sound effects (not generative AI)."""
import hashlib
import json
import math
import random
import struct
import tempfile
import wave
from pathlib import Path
from ..database.db import ROOT


def synthesize_sound(novel_id: int, kind: str, duration: float, seed: int, algorithm: str = 'procedural-v2') -> tuple[str, str]:
    if algorithm != 'procedural-v2': raise ValueError('Unsupported procedural sound algorithm')
    config = {'algorithm':algorithm, 'kind':kind, 'duration':duration, 'seed':seed}
    digest = hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
    folder = ROOT / 'novels' / str(novel_id) / 'sounds'; folder.mkdir(parents=True,exist_ok=True)
    path = folder / f'procedural-{digest}.wav'
    if not path.is_file():
        generator = random.Random(seed); rate = 22050; length = round(duration * rate)
        slow = 0.0; previous = 0.0
        magic_phase = generator.uniform(0, 2 * math.pi)
        magic_base = 450 + generator.uniform(-60, 60)
        with tempfile.NamedTemporaryFile(dir=folder, suffix='.wav', delete=False) as tmp:
            temporary = Path(tmp.name)
        try:
            with wave.open(str(temporary),'wb') as audio:
                audio.setparams((1,2,rate,0,'NONE','not compressed'))
                block = bytearray()
                for i in range(length):
                    t = i / rate
                    envelope = min(1.0, t / .1, max(0.0, (duration-t) / .1))
                    if kind == 'wind':
                        slow += .015 * (generator.uniform(-1,1) - slow)
                        sample = slow * (.45 + .3*math.sin(2*math.pi*.23*t)) * 1.7
                    elif kind == 'rain':
                        noise = generator.uniform(-1,1)
                        sample = .25 * (noise - .75*previous); previous = noise
                    else:
                        frequency = magic_base + 220*math.sin(2*math.pi*.8*t + magic_phase)
                        sample = .22*math.sin(2*math.pi*frequency*t) * (.6 + .4*math.sin(2*math.pi*3*t))
                    sample = max(-.9,min(.9,sample*envelope))
                    block.extend(struct.pack('<h',round(sample*32767)))
                    if len(block) >= 16384: audio.writeframesraw(block); block.clear()
                if block: audio.writeframesraw(block)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return str(path.relative_to(ROOT)), json.dumps(config,sort_keys=True)
