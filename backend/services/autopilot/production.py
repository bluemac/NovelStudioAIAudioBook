"""Small, checkpointed production steps built on the existing episode worker.

A step never waits for a child job. Paid production requires explicit approval
of the bound per-episode estimates before jobs enter the existing reservation path.
"""
import hashlib
import json
import logging
import math
from decimal import Decimal
import re
import os
from uuid import UUID, uuid5
from sqlalchemy import select, update
from fastapi import HTTPException
from ...database.db import Session
from ...models import AutopilotRun, Chapter, Character, CharacterReferenceItem, SoundAsset, Job, Novel, PaidDirectorAttempt, PaidReferenceAttempt, ReferenceGenerationJob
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
        data['jobs']=[{'id':job.id,'chapter_id':job.chapter_id,'status':job.status,'stage':job.stage,'progress':job.progress,'error':job.error,'estimated_micros':job.estimate_micros,'reserved_micros':job.reserved_micros} for job in jobs]
        data['episode_reserved_micros']=sum(job.reserved_micros for job in jobs)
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
            is_reference=run.stage=='references_wait'
            ids = state.get('reference_job_ids', []) if is_reference else state.get('job_ids', [])
            model=ReferenceGenerationJob if is_reference else Job
            children = list(db.scalars(select(model).where(model.id.in_(ids)))) if ids else []
            if run.cancel_requested:
                for job in children:
                    if job.status in ('queued','running'): job.cancel_requested = 1
            if not children or all(job.status not in ('queued','running','finalizing','scheduled','paused') for job in children):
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
                if run.cancel_requested:
                    run.status='cancelled';run.stage='cancelled';run.error=None;db.commit();return
                run.status = 'failed'
                run.error = str(exc.detail) if isinstance(exc, HTTPException) and isinstance(exc.detail, str) else 'Production step failed; inspect the worker log and retry.'
                db.commit()

def _step(run_id):
    from ...api.main import analyze_chapter, persist_plan_revision, estimate_for_chapter, prepare_job, provider_selections, animation_estimate, configured_local_video, include_paid_video_estimate, create_reference_job, reference_inputs, reference_quote, PaidReferenceApproval
    from ..animation_planning import AnimationEstimateRequest, scene_seconds
    from ...api.main import paid_director_quote, start_paid_analysis, PaidDirectorCreate
    with Session() as db:
        run = db.get(AutopilotRun, run_id)
        if not run or run.status != 'running': return
        state = json.loads(run.state_json or '{}'); settings = json.loads(run.settings_json)
        warnings = state.setdefault('warnings', [])
        if state.get('chapter_ids'):
            known_tokens=[str(uuid5(UUID('ad0d352e-5aa7-48af-afaf-340e4b731cde'),f'{run.id}:{cid}')) for cid in state['chapter_ids']]
            state['planning_spent_micros']=sum(a.estimate_micros for a in db.scalars(select(PaidDirectorAttempt).where(PaidDirectorAttempt.token.in_(known_tokens))))
        if state.get('reference_job_ids'):
            state['reference_spent_micros']=sum(a.estimate_micros for a in db.scalars(select(PaidReferenceAttempt).where(PaidReferenceAttempt.job_id.in_(state['reference_job_ids']))))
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
                    preferences=provider_selections(db)
                    director=(preferences['director'] or os.environ.get('DIRECTOR_PROVIDER','mock')).lower()
                    if director in ('runpod','openai','anthropic'):
                        # Deterministic request identities allow recovery without repeating an uncertain submission.
                        attempt_token=str(uuid5(UUID('ad0d352e-5aa7-48af-afaf-340e4b731cde'),f'{run.id}:{chapter.id}'))
                        tokens=[str(uuid5(UUID('ad0d352e-5aa7-48af-afaf-340e4b731cde'),f'{run.id}:{cid}')) for cid in state['chapter_ids']]
                        attempts=list(db.scalars(select(PaidDirectorAttempt).where(PaidDirectorAttempt.token.in_(tokens))))
                        spent=sum(a.estimate_micros for a in attempts)
                        state['planning_spent_micros']=spent
                        existing=next((a for a in attempts if a.token==attempt_token),None)
                        if existing:
                            run.status='blocked';run.stage='planning_recovery'
                            run.error='A previous paid analysis has an unresolved result. Check its recovery status before continuing.'
                        else:
                            quote,details=paid_director_quote(db,chapter,'preserve',True)
                            director_config=details[0]
                            state['planning_next_estimate_micros']=quote['estimated_micros']
                            budget=settings.get('max_cost_micros',0)
                            binding={'run_id':run.id,'source_hash':run.source_hash,'director':director,'endpoint':director_config.endpoint_id,'model':director_config.model,'max_tokens':director_config.max_tokens,'input_rate':os.environ.get(director.upper()+'_DIRECTOR_INPUT_USD_PER_MILLION_TOKENS',''),'output_rate':os.environ.get(director.upper()+'_DIRECTOR_OUTPUT_USD_PER_MILLION_TOKENS',''),'monthly_limit_micros':quote['monthly_limit_micros'],'max_cost_micros':budget}
                            planning_token=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                            if spent+quote['estimated_micros']>budget:
                                run.status='blocked';run.stage='planning_budget'
                                run.error='The next analysis exceeds the configured production limit.'
                            elif state.get('planning_approved_token')!=planning_token:
                                state['estimate_token']=planning_token
                                run.stage='planning_authorization';run.status='awaiting_authorization'
                            else:
                                revision=chapter.plan_revision;chapter_id=chapter.id
                                request=PaidDirectorCreate(estimate_token=quote['estimate_token'],expected_revision=revision,mode='preserve',max_cost=Decimal(quote['estimated_micros'])/Decimal(1000000),paid_confirmed=True,autopilot_context=True)
                                db.close()
                                result=start_paid_analysis(chapter_id,request,UUID(attempt_token))
                                with Session() as fresh:
                                    current=fresh.get(AutopilotRun,run_id)
                                    if current and current.cancel_requested:
                                        current.status='cancelled';current.stage='cancelled';fresh.commit()
                                    elif current:
                                        if result['status']=='completed': current.status='queued'
                                        else:
                                            current.status='blocked';current.stage='planning_recovery'
                                            current.error='The paid analysis result is unresolved; review the existing attempt before continuing.'
                                        fresh.commit()
                                return
                    else:
                        db.close(); analyze_chapter(chapter.id, mode='preserve', only_if_unplanned=True, autopilot_context=True)
                        with Session() as fresh:
                            current=fresh.get(AutopilotRun,run_id)
                            if current:
                                current.status='cancelled' if current.cancel_requested else 'queued'
                                if current.cancel_requested: current.stage='cancelled'
                                fresh.commit()
                        return
                state['analyzed_chapters'] = state.get('analyzed_chapters',0)+1
                run.progress=10+int(30*state['analyzed_chapters']/len(state['chapter_ids']))
            else:
                prefs=provider_selections(db)
                image_provider=(prefs['image'] or os.environ.get('IMAGE_PROVIDER','mock')).lower()
                run.stage=('reference_estimate' if image_provider=='runpod' else 'reference_queue') if not settings['simulate'] and image_provider in ('comfyui','runpod') else 'preparing'
                run.progress=42
                state['characters']=[{'name':c.name,'voice':c.voice_id} for c in db.scalars(select(Character).where(Character.novel_id==run.novel_id).order_by(Character.id))]
        elif run.stage == 'reference_estimate':
            quotes=[]
            for character in db.scalars(select(Character).where(Character.novel_id==run.novel_id).order_by(Character.id)):
                existing=db.scalar(select(CharacterReferenceItem.id).where(CharacterReferenceItem.character_id==character.id, (CharacterReferenceItem.approved==1) | (CharacterReferenceItem.autopilot_authorized==1), CharacterReferenceItem.start_chapter.is_not(None)).limit(1))
                if existing: continue
                _,image_settings,prompt=reference_inputs(db,character.id,True)
                quote=reference_quote(db,character.id,image_settings,prompt)
                quotes.append({'character_id':character.id,**quote})
            state['reference_quotes']=quotes
            reference_total=sum(q['estimate_micros'] for q in quotes)
            state['reference_estimated_micros']=reference_total
            if not quotes:
                run.stage='preparing'
            elif reference_total+state.get('planning_spent_micros',0)>settings.get('max_cost_micros',0):
                run.status='blocked';run.stage='reference_budget'
                run.error='Character references exceed the remaining production limit.'
            else:
                binding={'run_id':run.id,'source_hash':run.source_hash,'quotes':quotes,'max_cost_micros':settings['max_cost_micros']}
                state['estimate_token']=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                run.stage='reference_authorization';run.status='awaiting_authorization'
        elif run.stage == 'reference_queue':
            characters=list(db.scalars(select(Character).where(Character.novel_id==run.novel_id).order_by(Character.id)))
            missing=[]
            for character in characters:
                existing=db.scalar(select(CharacterReferenceItem.id).where(CharacterReferenceItem.character_id==character.id, (CharacterReferenceItem.approved==1) | (CharacterReferenceItem.autopilot_authorized==1), CharacterReferenceItem.start_chapter.is_not(None)).limit(1))
                if not existing: missing.append(character.id)
            db.close()
            ids=[];failures=[]
            for character_id in missing:
                with Session() as check:
                    pending=check.get(AutopilotRun,run_id)
                    if not pending or pending.cancel_requested: break
                token=uuid5(UUID('7f30a26b-8db6-4781-bced-f6c408388508'),f'{run_id}:{character_id}')
                quote=next((q for q in state.get('reference_quotes',[]) if q['character_id']==character_id),None)
                approval=PaidReferenceApproval(estimate_token=quote['estimate_token'],max_cost=Decimal(quote['estimate_micros'])/Decimal(1000000),paid_confirmed=True) if quote else None
                if quote and state.get('reference_approved_token')!=state.get('estimate_token'):
                    failures.append(f'Character {character_id}: reference approval is missing.');continue
                try: ids.append(create_reference_job(character_id,approval,token,True)['id'])
                except HTTPException as exc: failures.append(f'Character {character_id}: {exc.detail}')
            with Session() as fresh:
                current=fresh.get(AutopilotRun,run_id)
                if not current: return
                current_state=json.loads(current.state_json or '{}')
                current_state.setdefault('warnings',[]).extend(failures)
                current_state['reference_job_ids']=ids
                current.state_json=json.dumps(current_state,ensure_ascii=False)
                current.stage='references_wait' if ids else ('cancelled' if current.cancel_requested else 'preparing')
                current.status='waiting' if ids else ('cancelled' if current.cancel_requested else 'queued')
                fresh.commit()
            return
        elif run.stage == 'references_wait':
            jobs=list(db.scalars(select(ReferenceGenerationJob).where(ReferenceGenerationJob.id.in_(state.get('reference_job_ids',[])))))
            chapters=list(db.scalars(select(Chapter).where(Chapter.novel_id==run.novel_id).order_by(Chapter.number)))
            for job in jobs:
                if job.status!='completed' or not job.reference_id:
                    warnings.append(f'Character {job.character_id}: reference generation unavailable; scene artwork will use text descriptions.')
                    continue
                item=db.get(CharacterReferenceItem,job.reference_id)
                character=db.get(Character,job.character_id)
                if not item or not character or character.novel_id!=run.novel_id: continue
                first=next((c.number for c in chapters if any(character.name.casefold() in [n.casefold() for n in scene.characters] or any(seg.speaker.casefold()==character.name.casefold() for seg in scene.segments) for scene in Plan.model_validate_json(c.plan).scenes)),None)
                if first is None: continue
                item.autopilot_authorized=1;item.start_chapter=first;item.label='Autopilot selected; not manually reviewed';item.revision+=1
            run.stage='preparing';run.progress=45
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
                image_provider = (prefs['image'] or os.environ.get('IMAGE_PROVIDER','mock')).lower()
                skipped = set()
                for scene_index,scene in enumerate(plan.scenes):
                    # Enrich only the deterministic Director's raw-text fallback.
                    original_prefix=f'{novel.style}, '
                    if scene.image_asset_id is None and scene.visual_prompt.startswith(original_prefix) and scene.visual_prompt[len(original_prefix):].startswith(scene.description[:80]):
                        framing=('wide establishing shot','medium cinematic shot','close-up portrait','over-the-shoulder composition')[scene_index%4]
                        cast=', '.join(scene.characters) if scene.characters else 'the story setting'
                        location='' if scene.location in ('','unknown') else f', location: {scene.location}'
                        scene.visual_prompt=f'{novel.style}, {framing} of {cast}{location}; cinematic lighting and composition; scene context: {scene.description[:220]}'
                    if not scene.sound_effects:
                        content=' '.join([scene.description,*[segment.text for segment in scene.segments]]).casefold()
                        scene.sound_effects=[word for word in ('rain','wind','thunder','footsteps','ocean','crowd') if re.search(r'\b'+word+r'\b',content)][:2]
                    # Preserve manually selected assets and existing directions.
                    if not scene.animation_prompt.strip():
                        scene.animation_prompt = (scene.description + '; ' + scene.camera + '; preserve the visual composition and appearance').strip('; ')[:2000]
                    if not scene.animation_priority:
                        scene.animation_priority = 5 if re.search(r'(?i)\b(fight|battle|attack|chase|run|escape|magic|shout)\b', scene.description) else 2
                    if scene.image_asset_id is None and scene.reference_item_id is None and image_provider in ('comfyui','runpod'):
                        for name in scene.characters:
                            character=characters.get(name.casefold())
                            if not character: continue
                            ref=db.scalar(select(CharacterReferenceItem).where(CharacterReferenceItem.character_id==character.id, ((CharacterReferenceItem.approved==1) | (CharacterReferenceItem.autopilot_authorized==1)), CharacterReferenceItem.start_chapter.is_not(None), CharacterReferenceItem.start_chapter<=chapter.number, (CharacterReferenceItem.end_chapter.is_(None) | (CharacterReferenceItem.end_chapter>=chapter.number))).order_by(CharacterReferenceItem.id))
                            if ref: scene.reference_item_id=ref.id; break
                    if not scene.sound_cues:
                        for effect in scene.sound_effects[:2]:
                            if not effect.strip(): continue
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
                                    db.add(match);db.flush();db.commit();assets.append(match)
                            if match:
                                anchor=next((segment.id for segment in scene.segments if effect.casefold() in segment.text.casefold()),None)
                                scene.sound_cues.append(SoundCue(asset_id=match.id,anchor_segment_id=anchor,offset=0,volume=0.25,fade_in=0.1,fade_out=0.1))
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
            chapters=list(db.scalars(select(Chapter).where(Chapter.novel_id==run.novel_id).order_by(Chapter.number)))
            video_settings=None
            if not settings['simulate'] and settings['mode']!='economy':
                prefs=provider_selections(db)
                video_settings=configured_local_video(prefs['video'],prefs['local_config'])
            for chapter in chapters:
                plan=Plan.model_validate_json(chapter.plan)
                if settings['simulate']:
                    from ..animation_planning import estimate as estimate_animation
                    allocation=estimate_animation(plan,chapter.id,chapter.plan_revision,AnimationEstimateRequest(mode=settings['mode'],max_seconds=3600,expected_plan_revision=chapter.plan_revision))
                    estimates.append({'chapter_id':chapter.id,'scenes':len(plan.scenes),'estimated_paid_total_micros':None,'simulated':True,'animation_planning':allocation,'estimated_runtime_seconds':sum(scene_seconds(scene) for scene in plan.scenes)})
                else:
                    quote=estimate_for_chapter(db,chapter)[2]
                    estimates.append({'chapter_id':chapter.id,'scenes':len(plan.scenes), **quote})
            if not settings['simulate'] and video_settings:
                remaining_seconds=settings.get('max_animated_seconds',3600.0)
                remaining_budget=max(0,settings.get('max_cost_micros',0)-state.get('planning_spent_micros',0)-state.get('reference_spent_micros',0)-sum(e['estimated_paid_total_micros'] for e in estimates))
                for chapter, quote in zip(chapters,estimates):
                    plan=Plan.model_validate_json(chapter.plan)
                    # Fixed clip providers require headroom to round up to 6/10 seconds.
                    desired=max(10.0,math.ceil(sum(scene_seconds(scene) for scene in plan.scenes)/6)*10.0)
                    seconds=min(remaining_seconds,desired)
                    if seconds<=0: continue
                    is_paid=video_settings.provider in ('runpod_hailuo','runway_kling')
                    request=AnimationEstimateRequest(mode=settings['mode'],max_seconds=seconds,max_cost_micros=remaining_budget if is_paid else 0,expected_plan_revision=chapter.plan_revision)
                    allocation=animation_estimate(chapter.id,request)
                    if not allocation['allocations']: continue
                    quote['animation_request']={'max_animated_seconds':seconds,'max_animation_cost_micros':request.max_cost_micros,'animation_estimate_token':allocation['estimate_token']}
                    quote['animation_planning']=allocation
                    if is_paid:
                        include_paid_video_estimate(quote,allocation)
                        remaining_budget-=allocation['estimated_cost_micros']
                    remaining_seconds-=allocation['estimated_seconds']
            state['estimates']=estimates
            novel=db.get(Novel,run.novel_id)
            state['youtube_metadata']={'suggested_title':novel.title,'suggested_description':f'An audiobook presentation of {novel.title}.', 'tags':[novel.title,'audiobook'], 'chapter_timestamps':None}
            if settings['simulate']:
                warnings.append('Simulation only: no speech, artwork, animation, sound, or video was generated.')
                run.stage='simulated_completion'; run.status='simulated'; run.progress=100
            elif any(e.get('provider') == 'mock' for e in estimates):
                run.stage='configuration';run.status='blocked'
                run.error='Mock artwork cannot produce a publishable episode. Configure a real image provider or choose simulation.'
            elif settings['mode'] != 'economy' and (not video_settings or any(not e.get('animation_request') for e in estimates)):
                run.stage='animation';run.status='blocked'
                run.error='Animation is unavailable or no clip fits the configured production budget and duration. Adjust settings or use Economy.'
            else:

                if (provider_selections(db)['image'] or os.environ.get('IMAGE_PROVIDER','mock')).lower() not in ('comfyui','runpod'):
                    warnings.append('Automatic character reference generation is unavailable for the selected image provider; existing references can be reused.')
                total=sum(e['estimated_paid_total_micros'] for e in estimates)
                state['estimated_total_micros']=total
                if any(e.get('paid_required') for e in estimates):
                    if total+state.get('planning_spent_micros',0)+state.get('reference_spent_micros',0)>settings.get('max_cost_micros',0):
                        run.stage='budget';run.status='blocked'
                        run.error='The configured production limit is lower than the estimated paid work. Create a run with a higher limit.'
                    else:
                        binding={'run_id':run.id,'source_hash':run.source_hash,'settings':settings,'estimates':estimates}
                        state['estimate_token']=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                        run.stage='authorization';run.status='awaiting_authorization';run.progress=55
                        run.error=None
                else:
                    run.stage='queueing';run.progress=55
        elif run.stage == 'queueing':
            ids=[]; preferences=provider_selections(db)
            for chapter in db.scalars(select(Chapter).where(Chapter.novel_id==run.novel_id).order_by(Chapter.number)):
                episode_estimate=next(e for e in state['estimates'] if e['chapter_id']==chapter.id)
                animation=episode_estimate.get('animation_request',{})
                paid=bool(episode_estimate.get('paid_required'))
                if paid and (not state.get('approved_estimate_token') or state['approved_estimate_token']!=state.get('estimate_token')):
                    raise HTTPException(403,'The production estimate has not been approved.')
                amount=episode_estimate.get('estimated_paid_total_micros',0)
                job=prepare_job(db,chapter,JobCreate(animation_mode=settings['mode'],expected_plan_revision=chapter.plan_revision,resolution=settings['resolution'],render_quality='balanced',embed_subtitles=True,normalize_audio=True,aspect_ratio='16:9',paid_confirmed=paid,approved_estimate_token=episode_estimate.get('estimate_token') if paid else None,max_cost=Decimal(amount)/Decimal(1000000) if paid else Decimal(0),**animation),preferences)
                db.flush();ids.append(job.id)
            state['job_ids']=ids;run.stage='producing';run.progress=60;run.status='waiting'
        elif run.stage == 'producing':
            jobs=list(db.scalars(select(Job).where(Job.id.in_(state.get('job_ids',[]))).order_by(Job.chapter_id)))
            if len(jobs)!=len(state.get('job_ids',[])) or any(j.status!='completed' for j in jobs):
                run.status='failed';run.error='An episode job failed or was cancelled. Review its details in Episode Studio.'
            else:
                run.stage='packaging';run.progress=90
        elif run.stage == 'packaging':
            chapters=list(db.scalars(select(Chapter).where(Chapter.novel_id==run.novel_id).order_by(Chapter.number)))
            jobs=list(db.scalars(select(Job).where(Job.id.in_(state.get('job_ids',[])))))
            jobs_by_chapter={job.chapter_id:job for job in jobs}
            if len(jobs)!=len(chapters) or any(c.id not in jobs_by_chapter or jobs_by_chapter[c.id].status!='completed' for c in chapters):
                raise RuntimeError('A completed episode is unavailable for packaging.')
            if settings['output']=='single':
                from .assembly import assemble
                # The renderer uses a separate session for cancellation checks.
                manifest=assemble(run.id,chapters,[jobs_by_chapter[c.id] for c in chapters],source_hash=run.source_hash,settings=settings)
                state['output_files']=['video','subtitles','thumbnail','manifest']
                state['youtube_metadata']['chapter_timestamps']=[{'title':c['title'],'start_seconds':c['start_seconds']} for c in manifest['chapters']]
                state['duration_seconds']=manifest['duration_seconds']
                state['animation_coverage']=manifest['animation']
                if settings['mode']=='full' and (manifest['animation']['coverage_percent'] is None or manifest['animation']['coverage_percent']<99.9):
                    warnings.append('Full animation was not achieved or coverage could not be measured; inspect the production manifest for still-image fallbacks.')
            else:
                from .assembly import assemble
                outputs=[]
                for chapter in chapters:
                    manifest=assemble(run.id,[chapter],[jobs_by_chapter[chapter.id]],chapter.id,source_hash=run.source_hash,settings=settings)
                    outputs.append({'chapter_id':chapter.id,'title':chapter.title,'job_id':jobs_by_chapter[chapter.id].id,'duration_seconds':manifest['duration_seconds'],'animation_coverage':manifest['animation']})
                state['series_outputs']=outputs
            run.status='completed_with_warnings';run.stage='completed';run.progress=100
            warnings.append('Suggested YouTube metadata is basic and should be reviewed before publishing.')
        if run.status=='running': run.status='queued'
        run.state_json=json.dumps(state,ensure_ascii=False); db.commit()
