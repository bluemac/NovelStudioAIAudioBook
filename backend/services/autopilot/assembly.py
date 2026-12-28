"""Assemble existing episode outputs; no AI or soundtrack generation here."""
import json
import re
import shutil
import subprocess
from pathlib import Path
from ...database.db import ROOT, Session
from ...models import AutopilotRun

_TIME=re.compile(r'^(\d+):(\d\d):(\d\d),(\d\d\d)$')

def seconds(value):
    match=_TIME.fullmatch(value.strip())
    if not match: raise ValueError('Invalid episode subtitle timestamp')
    h,m,s,ms=map(int,match.groups())
    if m>=60 or s>=60: raise ValueError('Invalid episode subtitle timestamp')
    return h*3600+m*60+s+ms/1000

def timestamp(value):
    ms=round(value*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def combine_subtitles(items):
    """Shift validated episode cues by the measured duration of prior episodes."""
    result=[]
    for text,offset in items:
        for block in re.split(r'\n\s*\n',text.strip()):
            if not block.strip(): continue
            lines=block.splitlines()
            if len(lines)<3 or not lines[0].strip().isdigit() or '-->' not in lines[1]: raise ValueError('Invalid episode subtitles')
            start,end=lines[1].split('-->',1)
            begin,finish=seconds(start)+offset,seconds(end)+offset
            if finish<=begin: raise ValueError('Invalid episode subtitle duration')
            result.append(f"{len(result)+1}\n{timestamp(begin)} --> {timestamp(finish)}\n"+'\n'.join(lines[2:]))
    return '\n\n'.join(result)+'\n' if result else ''

def run_command(args, run_id):
    """Use argument arrays and periodically check the durable cancellation flag."""
    process=subprocess.Popen(args,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True)
    try:
        while True:
            try:
                _,stderr=process.communicate(timeout=1)
                break
            except subprocess.TimeoutExpired:
                with Session() as db:
                    current=db.get(AutopilotRun,run_id)
                    if not current or current.cancel_requested: raise InterruptedError('Production cancelled')
        if process.returncode: raise RuntimeError(f'Export assembly failed (exit {process.returncode}); check the worker log.')
    finally:
        if process.poll() is None:
            process.terminate()
            try: process.communicate(timeout=3)
            except subprocess.TimeoutExpired: process.kill();process.communicate()

def assemble(run_id, chapters, jobs, chapter_id=None, source_hash=None, settings=None):
    from ...api.main import episode_output_path
    from ...jobs.worker import FFMPEG, duration
    folder=ROOT/'autopilot'/str(run_id)
    if chapter_id is not None: folder=folder/'chapters'/str(int(chapter_id))
    folder.mkdir(parents=True,exist_ok=True)
    segments=[]; subtitles=[];offset=0;generated=0.0;clip_count=0;fallbacks=[];coverage_known=True;provenance=[]
    for chapter,job in zip(chapters,jobs):
        video=episode_output_path(job.id,'episode.mp4')
        srt=episode_output_path(job.id,'episode.srt')
        if not video or not srt: raise RuntimeError('A completed episode export is missing; review Episode Studio.')
        seconds_actual=duration(video)
        segments.append({'chapter_id':chapter.id,'title':chapter.title,'job_id':job.id,'start_seconds':offset,'duration_seconds':seconds_actual,'path':video})
        subtitles.append((srt.read_text(encoding='utf-8'),offset));offset+=seconds_actual
        timeline=episode_output_path(job.id,'timeline.json')
        if not timeline:
            coverage_known=False
        else:
            data=json.loads(timeline.read_text(encoding='utf-8'))
            provenance.append({'chapter_id':chapter.id,'job_id':job.id,'scenes':[{'id':scene.get('id'),'image':scene.get('image_provenance'),'animation':scene.get('animation'),'voices':[{'speaker':line.get('speaker'),'provider':line.get('voice_provider'),'voice_id':line.get('voice_id')} for line in scene.get('speech',[])]} for scene in data.get('scenes',[])]})
            for scene in data.get('scenes',[]):
                animation=scene.get('animation',{})
                if 'generated_seconds' not in animation:
                    coverage_known=False;continue
                generated+=max(0,float(animation['generated_seconds']))
                clip_count+=int(animation.get('clip_count',0))
                if animation.get('status') in ('economy','economy_fallback') or animation.get('partial'):
                    fallbacks.append({'chapter_id':chapter.id,'scene':scene.get('index'),'reason':animation.get('fallback_reason') or animation.get('status','unknown'),'partial':bool(animation.get('partial'))})
    if not segments: raise RuntimeError('There are no completed episodes to assemble.')
    manifest={'version':1,'source_sha256':source_hash,'production_settings':settings or {},'provenance':provenance,'duration_seconds':offset,'animation':{'coverage_known':coverage_known,'generated_seconds':min(offset,generated) if coverage_known else None,'coverage_percent':round(100*min(offset,generated)/offset,1) if coverage_known and offset else None,'clip_count':clip_count,'fallback_scenes':fallbacks},'chapters':[{k:v for k,v in row.items() if k!='path'} for row in segments]}
    listing=folder/'concat.txt'
    listing.write_text(''.join("file '"+str(row['path']).replace("'", "'\\''")+"'\n" for row in segments),encoding='utf-8')
    temporary=folder/'combined.tmp.mp4'
    if len(segments)==1:
        shutil.copyfile(segments[0]['path'],temporary)
    else:
        run_command([FFMPEG,'-loglevel','error','-y','-f','concat','-safe','0','-i',str(listing),'-map','0:v:0','-map','0:a:0','-c','copy',str(temporary)],run_id)
    temporary.replace(folder/'video.mp4')
    (folder/'subtitles.srt').write_text(combine_subtitles(subtitles),encoding='utf-8')
    thumb=folder/'thumbnail.tmp.jpg'
    run_command([FFMPEG,'-loglevel','error','-y','-i',str(segments[0]['path']),'-frames:v','1',str(thumb)],run_id)
    thumb.replace(folder/'thumbnail.jpg')
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return manifest
