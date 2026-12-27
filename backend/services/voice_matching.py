"""Approximate local voice selection from a user-selected speech sample.

This compares simple acoustic features, not identity; music, acting and noise
can affect the result. No remote provider or voice cloning is involved.
"""
import math
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from ..providers.media import VOICES
from .references.video_frames import ffmpeg_binary

MAC_VOICES={'en-us':'Samantha','en-sc':'Daniel','en-westindies':'Kathy','en-uk-north':'Fred','en-uk-rp':'Albert','en':'Ralph'}
PROMPT='The stars are bright tonight. We will find our way home.'


def features(path: Path):
    os.environ['OPENBLAS_NUM_THREADS']=os.environ.get('NOVELSTUDIO_TRANSCRIPTION_THREADS','1')
    os.environ['OMP_NUM_THREADS']=os.environ.get('NOVELSTUDIO_TRANSCRIPTION_THREADS','1')
    import numpy as np
    try:
        with wave.open(str(path),'rb') as wav:
            rate=wav.getframerate();channels=wav.getnchannels();width=wav.getsampwidth();frames=wav.getnframes()
            if width!=2 or channels not in (1,2) or not 8000<=rate<=48000 or not rate<=frames<=rate*65:
                raise ValueError('Use a WAV sample between 1 and 60 seconds containing speech.')
            samples=np.frombuffer(wav.readframes(frames),dtype='<i2').astype(np.float32).reshape(-1,channels).mean(axis=1)/32768
    except (wave.Error,EOFError) as exc:raise ValueError('The sample must be a valid uncompressed WAV file.') from exc
    return sample_features(samples,rate)


def sample_features(samples,rate):
    import numpy as np
    size=round(rate*.04);step=round(rate*.08);pitches=[];centroids=[]
    window=np.hanning(size)
    for start in range(0,len(samples)-size+1,step):
        segment=samples[start:start+size];segment=segment-segment.mean()
        if np.sqrt(np.mean(segment*segment))<0.008:continue
        segment=segment*window
        power=np.abs(np.fft.rfft(segment))**2
        freqs=np.fft.rfftfreq(size,1/rate)
        if power.sum()<=1e-10:continue
        centroids.append(float((freqs*power).sum()/power.sum()))
        correlation=np.fft.irfft(np.abs(np.fft.rfft(segment,n=size*2))**2,n=size*2)[:size]
        low=max(1,int(rate/350));high=min(size-1,int(rate/70))
        if high<=low or correlation[0]<=0:continue
        lag=low+int(np.argmax(correlation[low:high+1]))
        if correlation[lag]/correlation[0]>=0.25:pitches.append(rate/lag)
    if len(pitches)<3 or len(centroids)<3:raise ValueError('Not enough clear speech detected. Choose a longer, quieter sample of one speaker.')
    return (float(np.median(np.log(pitches))),float(np.median(np.log(np.maximum(centroids,1)))))


def local_reference(voice: str, folder: Path):
    output=folder/(voice+'.wav')
    if shutil.which('espeak-ng'):
        args=['espeak-ng','-v',voice,'-w',str(output),PROMPT]
        subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True,timeout=45)
    elif shutil.which('say'):
        aiff=folder/(voice+'.aiff')
        subprocess.run(['say','-v',MAC_VOICES[voice],'-o',str(aiff),PROMPT],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True,timeout=45)
        subprocess.run([ffmpeg_binary(),'-nostdin','-v','error','-i',str(aiff),'-ac','1','-ar','24000','-c:a','pcm_s16le','-y',str(output)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True,timeout=45)
    else:raise RuntimeError('Install espeak-ng or use macOS speech to compare local voices.')
    return output


def choose_system_voice(sample: Path, used: set[str]):
    target=features(sample);scores=[]
    with tempfile.TemporaryDirectory(prefix='novelstudio-voice-match-') as directory:
        for voice in VOICES:
            if voice=='en-us':continue  # Reserved for the default narrator.
            try:
                candidate=features(local_reference(voice,Path(directory)))
                distance=math.hypot((target[0]-candidate[0])/.35,(target[1]-candidate[1])/.55)
                scores.append((distance,voice))
            except (ValueError, OSError, subprocess.SubprocessError):continue
    if not scores:raise RuntimeError('No built-in voices could be compared. Check local speech and FFmpeg installation.')
    unused=[item for item in scores if item[1] not in used]
    return min(unused or scores)[1]
