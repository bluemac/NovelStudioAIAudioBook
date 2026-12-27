"""Provisional speech grouping; not trained speaker recognition or identification."""
import math
import os
import wave
from pathlib import Path
from .voice_matching import sample_features

MAX_SEGMENTS=1500
MAX_GROUPS=12

def group_speech(audio:Path,timings:list):
    os.environ['OPENBLAS_NUM_THREADS']=os.environ.get('NOVELSTUDIO_TRANSCRIPTION_THREADS','1')
    os.environ['OMP_NUM_THREADS']=os.environ.get('NOVELSTUDIO_TRANSCRIPTION_THREADS','1')
    import numpy as np
    groups=[];unknown=[]
    with wave.open(str(audio),'rb') as wav:
        rate=wav.getframerate();channels=wav.getnchannels();width=wav.getsampwidth();frames=wav.getnframes()
        if width!=2 or channels!=1 or not 8000<=rate<=48000:raise ValueError('The extracted audio is not a supported mono WAV file.')
        for row in timings[:MAX_SEGMENTS]:
            start,end=row['start'],row['end']
            if not (math.isfinite(start) and math.isfinite(end) and 0<=start<end<=frames/rate+0.1):continue
            # A Whisper segment can contain multiple speakers; cap the preview
            # and feature window rather than claiming verified speaker turns.
            end=min(end,start+20,frames/rate)
            if end-start<1:unknown.append({'start':start,'end':end,'text':row['text']});continue
            wav.setpos(min(frames,int(start*rate)));raw=wav.readframes(int((end-start)*rate))
            samples=np.frombuffer(raw,dtype='<i2').astype(np.float32)/32768
            try:vector=sample_features(samples,rate)
            except ValueError:unknown.append({'start':start,'end':end,'text':row['text']});continue
            ranked=sorted((math.hypot((vector[0]-g['_center'][0])/.35,(vector[1]-g['_center'][1])/.55),g['id'],g) for g in groups)
            if ranked and (ranked[0][0]<.65 or len(groups)>=MAX_GROUPS):
                distance,_,target=ranked[0]
                # Do not force ambiguous speech into an unrelated group.
                if distance>=1.2:unknown.append({'start':start,'end':end,'text':row['text']});continue
                n=len(target['segments']);target['_center']=[(target['_center'][i]*n+vector[i])/(n+1) for i in range(2)]
            else:
                target={'id':len(groups)+1,'_center':list(vector),'segments':[]};groups.append(target)
            target['segments'].append({'start':round(start,3),'end':round(end,3),'text':row['text']})
    for group in groups:group.pop('_center')
    return {'groups':groups,'ungrouped':unknown,'truncated':len(timings)>MAX_SEGMENTS}
