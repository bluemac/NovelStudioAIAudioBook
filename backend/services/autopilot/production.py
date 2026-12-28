"""Small, checkpointed production steps built on the existing episode worker.

A step never waits for a child job. Paid paths stay blocked until consolidated
approval can be bound to the existing per-job reservation machinery.
"""
import hashlib
import json
import logging
import re
from sqlalchemy import select, update
from fastapi import HTTPException
from ...database.db import Session
from ...models import AutopilotRun, Chapter, Character, CharacterReferenceItem, SoundAsset, Job, Novel
from ...schemas import Plan, SoundCue
from ...providers.director import OfflineDirector, preserves_full_source
from ...schemas import JobCreate

MAX_SECTION = 20000

def split_source(source):
    """Split at headings and paragraph boundaries while retaining every character."""
    headings = list(re.finditer(r'(?im)^[ \t]*(?:chapter|prologue|epilogue)\b[^\r\n]{0,180}(?=\r?$)', source))
    starts = [m.start() for m in headings if m.start() > 0 and (m is not headings[0] or source[:m.start()].strip())]
    bounds = [0, *starts, len(source)]
    pieces = []
    for start, end in zip(bounds, bounds[1:]):
        part = source[start:end]
        while len(part) > MAX_SECTION:
            cut = part.rfind('\n\n', 0, MAX_SECTION + 1)
            if cut < MAX_SECTION // 3:
                cut = part.rfind(' ', 0, MAX_SECTION + 1)
            if cut < MAX_SECTION // 3:
                cut = MAX_SECTION
            pieces.append(part[:cut]); part = part[cut:]
        if part:
            if not part.strip() and pieces: pieces[-1] += part
            else: pieces.append(part)
    assert ''.join(pieces) == source
    return pieces

def public(run, db=None):
    data = json.loads(run.state_json or '{}')
    if db is not None and data.get('job_ids'):
        jobs=list(db.scalars(select(Job).where(Job.id.in_(data['job_ids'])).order_by(Job.chapter_id)))
        data['jobs']=[{'id':job.id,'chapter_id':job.chapter_id,'status':job.status,'stage':job.stage,'progress':job.progress,'error':job.error} for job in jobs]
    return {'id':run.id, 'novel_id':run.novel_id, 'stage':run.stage,
            'status':run.status, 'progress':run.progress, 'error':run.error,
            'settings':json.loads(run.settings_json), 'state':data,
            'cancel_requested':bool(run.cancel_requested), 'created_at':run.created_at.isoformat()}

def claim():
    with Session() as db:
        run_id = db.scalar(select(AutopilotRun.id).where(AutopilotRun.status == 'queued').order_by(AutopilotRun.id).limit(1))
        if run_id is None: return None
        result = db.execute(update(AutopilotRun).where(AutopilotRun.id == run_id, AutopilotRun.status == 'queued').values(status='running'))
        db.commit()
        return run_id if result.rowcount else None

def recover():
    with Session() as db:
        db.execute(update(AutopilotRun).where(AutopilotRun.status == 'running').values(status='queued'))
        db.commit()

def wake_waiting():
    """Only wake a parent after all child jobs have finished; never occupy a worker waiting."""
    with Session() as db:
        for run in db.scalars(select(AutopilotRun).where(AutopilotRun.status == 'waiting')):
            state = json.loads(run.state_json or '{}')
            ids = state.get('job_ids', [])
            children = list(db.scalars(select(Job).where(Job.id.in_(ids)))) if ids else []
            if run.cancel_requested:
                for job in children:
                    if job.status in ('queued','running'): job.cancel_requested = 1
            if not children or all(job.status not in ('queued','running','scheduled','paused') for job in children):
                run.status = 'queued'
        db.commit()

def step(run_id):
    try:
        _step(run_id)
    except Exception as exc:
        logging.exception('Autopilot step failed for run %s', run_id)
        with Session() as db:
            run = db.get(AutopilotRun, run_id)
            if run:
                run.status = 'failed'
                run.error = str(exc.detail) if isinstance(exc, HTTPException) and isinstance(exc.detail, str) else 'Production step failed; inspect the worker log and retry.'
                db.commit()

def _step(run_id):
    from ...api.main import analyze_chapter, persist_plan_revision, estimate_for_chapter, prepare_job, provider_selections, animation_estimate, configured_local_video
    from ..animation_planning import AnimationEstimateRequest, scene_seconds
    with Session() as db:
        run = db.get(AutopilotRun, run_id)
        if not run or run.status != 'running': return
        state = json.loads(run.state_json or '{}'); settings = json.loads(run.settings_json)
        warnings = state.setdefault('warnings', [])
        if run.cancel_requested:
            run.status='cancelled'; run.stage='cancelled'; db.commit(); return
        if run.stage == 'importing':
            pieces = split_source(run.source_text)
            if len(pieces) > 500: raise ValueError('Source exceeds the 500-section limit')
            chapters = list(db.scalars(select(Chapter).where(Chapter.novel_id == run.novel_id).order_by(Chapter.number)))
            if not chapters:
                for i, part in enumerate(pieces, 1):
                    first = part.strip().splitlines()[0] if part.strip() else ''
                    title = first[:200] if re.match(r'(?i)^(chapter|prologue|epilogue)\b', first) else f'Chapter {i}'
                    db.add(Chapter(novel_id=run.novel_id, number=i, title=title, text=part))
                db.flush(); chapters = list(db.scalars(select(Chapter).where(Chapter.novel_id == run.novel_id).order_by(Chapter.number)))
            state['chapter_ids'] = [c.id for c in chapters]
            run.stage='analyzing'; run.progress=10
        elif run.stage == 'analyzing':
            chapter = db.scalar(select(Chapter).where(Chapter.novel_id==run.novel_id, Chapter.plan.is_(None)).order_by(Chapter.number).limit(1))
            if chapter:
                if settings['simulate']:
                    novel=db.get(Novel,run.novel_id)
                    plan=OfflineDirector().analyze(chapter.id,chapter.text,novel.style,[])
                    if not preserves_full_source(chapter.text,plan): raise ValueError('Director did not preserve source')
                    persist_plan_revision(db,chapter,plan,chapter.plan_revision)
                else:
                    # Existing route blocks paid Directors without their own approval.
                    db.close(); analyze_chapter(chapter.id, mode='preserve', only_if_unplanned=True)
                    with Session() as fresh:
                        current=fresh.get(AutopilotRun,run_id)
                        if current and not current.cancel_requested: current.status='queued'; fresh.commit()
                    return
                state['analyzed_chapters'] = state.get('analyzed_chapters',0)+1
                run.progress=10+int(30*state['analyzed_chapters']/len(state['chapter_ids']))
            else:
                run.stage='preparing'; run.progress=42
                state['characters']=[{'name':c.name,'voice':c.voice_id} for c in db.scalars(select(Character).where(Character.novel_id==run.novel_id).order_by(Character.id))]
        elif run.stage == 'preparing':
            done = state.setdefault('prepared_chapters', [])
            chapter = next((c for c in db.scalars(select(Chapter).where(Chapter.novel_id==run.novel_id).order_by(Chapter.number)) if c.id not in done), None)
            if chapter:
                plan = Plan.model_validate_json(chapter.plan)
                novel = db.get(Novel, run.novel_id)
                if not novel.music_path and plan.music_source in ('novel','placeholder'):
                    plan.music_source = 'silence'
                assets = list(db.scalars(select(SoundAsset).where(SoundAsset.novel_id==run.novel_id)))
                characters = {c.name.casefold(): c for c in db.scalars(select(Character).where(Character.novel_id==run.novel_id))}
                prefs = provider_selections(db)
                image_provider = (prefs['image'] or 'mock').lower()
                skipped = set()
                for scene in plan.scenes:
                    # Preserve manually selected assets and existing directions.
                    if not scene.animation_prompt.strip():
                        scene.animation_prompt = (scene.description + '; ' + scene.camera + '; preserve the visual composition and appearance').strip('; ')[:2000]
                    if not scene.animation_priority:
                        scene.animation_priority = 5 if re.search(r'(?i)\b(fight|battle|attack|chase|run|escape|magic|shout)\b', scene.description) else 2
                    if scene.image_asset_id is None and scene.reference_item_id is None and image_provider in ('comfyui','runpod'):
                        for name in scene.characters:
                            character=characters.get(name.casefold())
                            if not character: continue
                            ref=db.scalar(select(CharacterReferenceItem).where(CharacterReferenceItem.character_id==character.id, CharacterReferenceItem.approved==1, CharacterReferenceItem.start_chapter.is_not(None), CharacterReferenceItem.start_chapter<=chapter.number, (CharacterReferenceItem.end_chapter.is_(None) | (CharacterReferenceItem.end_chapter>=chapter.number))).order_by(CharacterReferenceItem.id))
                            if ref: scene.reference_item_id=ref.id; break
                    if not scene.sound_cues:
                        for effect in scene.sound_effects[:2]:
                            match=next((a for a in assets if effect.casefold() in a.name.casefold() or a.name.casefold() in effect.casefold()),None)
                            if not match and not settings['simulate']:
                                # Non-musical, local effects only. Simulation never generates assets.
                                kind=next((k for k in ('rain','wind') if k in effect.casefold()),None)
                                if kind:
                                    from ..sound_synthesis import synthesize_sound
                                    seconds=min(6.0,max(2.0,scene_seconds(scene)))
                                    seed=int(hashlib.sha256(f'{run.novel_id}:{kind}:{seconds}'.encode()).hexdigest()[:8],16)
                                    path,recipe=synthesize_sound(run.novel_id,kind,seconds,seed)
                                    match=SoundAsset(novel_id=run.novel_id,name=f'Autopilot {kind}',path=path,source_type='procedural',generation_json=recipe,source_description='Locally synthesized sound effect')
                                    db.add(match);db.flush();assets.append(match)
                            if match: scene.sound_cues.append(SoundCue(asset_id=match.id,offset=0,volume=0.25,fade_in=0.1,fade_out=0.1))
                            else: skipped.add(effect)
                if skipped:
                    warning='No matching authorized sound asset for: '+', '.join(sorted(skipped))
                    if warning not in warnings: warnings.append(warning)
                if any(segment.speaker_needs_review or segment.director_needs_review for scene in plan.scenes for segment in scene.segments):
                    warning='Some speaker attributions need review in Episode Studio.'
                    if warning not in warnings: warnings.append(warning)
                persist_plan_revision(db,chapter,plan,chapter.plan_revision)
                done.append(chapter.id)
                run.progress=42+int(8*len(done)/len(state['chapter_ids']))
            else:
                run.stage='estimating';run.progress=50
        elif run.stage == 'estimating':
            estimates=[]
            video_settings=None
            if not settings['simulate'] and settings['mode']!='economy':
                prefs=provider_selections(db)
                video_settings=configured_local_video(prefs['video'],prefs['local_config'])
            animation_remaining=3600.0
            for chapter in db.scalars(select(Chapter).where(Chapter.novel_id==run.novel_id).order_by(Chapter.number)):
                if settings['simulate']:
                    plan=Plan.model_validate_json(chapter.plan)
                    from ..animation_planning import AnimationEstimateRequest, estimate as estimate_animation, scene_seconds
                    allocation=estimate_animation(plan,chapter.id,chapter.plan_revision,AnimationEstimateRequest(mode=settings['mode'],max_seconds=3600,expected_plan_revision=chapter.plan_revision))
                    estimates.append({'chapter_id':chapter.id,'scenes':len(plan.scenes),'estimated_paid_total_micros':None,'simulated':True,'animation_planning':allocation,'estimated_runtime_seconds':sum(scene_seconds(scene) for scene in plan.scenes)})
                else:
                    estimate=estimate_for_chapter(db,chapter)[2]
                    if video_settings and video_settings.provider not in ('runpod_hailuo','runway_kling'):
                        plan=Plan.model_validate_json(chapter.plan)
                        seconds=min(animation_remaining, sum(scene_seconds(scene) for scene in plan.scenes))
                        if seconds>0:
                            animation=animation_estimate(chapter.id,AnimationEstimateRequest(mode=settings['mode'],max_seconds=seconds,expected_plan_revision=chapter.plan_revision))
                            estimate['animation_request']={'max_animated_seconds':seconds,'animation_estimate_token':animation['estimate_token']}
                            animation_remaining-=animation['estimated_seconds']
                    estimates.append({'chapter_id':chapter.id,'scenes':len(json.loads(chapter.plan)['scenes']), **estimate})
            state['estimates']=estimates
            novel=db.get(Novel,run.novel_id)
            state['youtube_metadata']={'suggested_title':novel.title,'suggested_description':f'An audiobook presentation of {novel.title}.', 'chapter_timestamps':None}
            if settings['simulate']:
                warnings.append('Simulation only: no speech, artwork, animation, sound, or video was generated.')
                warnings.append('New character reference generation and paid animation authorization are not yet implemented in Autopilot.')
                run.stage='simulated_completion'; run.status='simulated'; run.progress=100
            elif any(e.get('paid_required') for e in estimates):
                run.stage='authorization';run.status='blocked'
                run.error='Consolidated paid authorization is not yet available. Use Episode Studio to review and authorize each job.'
            elif any(e.get('provider') == 'mock' for e in estimates):
                run.stage='configuration';run.status='blocked'
                run.error='Mock artwork cannot produce a publishable episode. Configure a real image provider or choose simulation.'
            elif settings['mode'] != 'economy' and (not video_settings or video_settings.provider in ('runpod_hailuo','runway_kling') or any(not e.get('animation_request') for e in estimates)):
                run.stage='animation';run.status='blocked'
                run.error='Automatic paid animation authorization or a usable local animation allocation is unavailable. Use Economy or plan animation in Episode Studio.'
            elif settings['output'] == 'single' and len(estimates)>1:
                run.stage='assembly';run.status='blocked'
                run.error='Automatic multi-chapter assembly is not yet available. Choose chapter-series output.'
            else:
                warnings.append('New character reference generation is not yet automatic. Existing library assets can be reused.')
                run.stage='queueing';run.progress=55
        elif run.stage == 'queueing':
            ids=[]; preferences=provider_selections(db)
            for chapter in db.scalars(select(Chapter).where(Chapter.novel_id==run.novel_id).order_by(Chapter.number)):
                episode_estimate=next(e for e in state['estimates'] if e['chapter_id']==chapter.id)
                animation=episode_estimate.get('animation_request',{})
                job=prepare_job(db,chapter,JobCreate(animation_mode=settings['mode'],expected_plan_revision=chapter.plan_revision,resolution=settings['resolution'],render_quality='balanced',embed_subtitles=True,normalize_audio=True,aspect_ratio='16:9',**animation),preferences)
                db.flush();ids.append(job.id)
            state['job_ids']=ids;run.stage='producing';run.progress=60;run.status='waiting'
        elif run.stage == 'producing':
            jobs=list(db.scalars(select(Job).where(Job.id.in_(state.get('job_ids',[]))).order_by(Job.chapter_id)))
            if len(jobs)!=len(state.get('job_ids',[])) or any(j.status!='completed' for j in jobs):
                run.status='failed';run.error='An episode job failed or was cancelled. Review its details in Episode Studio.'
            else:
                run.status='completed_with_warnings';run.stage='completed';run.progress=100
                warnings.append('YouTube metadata and combined export packaging are not yet available in Autopilot.')
        if run.status=='running': run.status='queued'
        run.state_json=json.dumps(state,ensure_ascii=False); db.commit()
