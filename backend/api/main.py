import asyncio
from datetime import datetime, timezone, timedelta
from contextlib import suppress
import hashlib
import tempfile
import shutil
import io
import ipaddress
import json
import logging
import os
import re
from pathlib import Path
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4
from urllib.parse import urlsplit
from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Query, Header, WebSocket, WebSocketDisconnect, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, update, delete, or_, and_, case, func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from pydantic import BaseModel, Field, field_validator
from ..database.db import ROOT, Session
from ..models import Novel, Chapter, Character, Job, UsageReservation, ProviderAttempt, PaidVoicePreviewAttempt, PaidDirectorAttempt, PaidCreativeProposal, DirectorBatchCache, PaidSoundAttempt, PaidReferenceAttempt, PaidSceneCandidateAttempt, PaidAnimationCandidateAttempt, VoiceCloneAttempt, StoryFact, SoundAsset, ImageAsset, CharacterReference, CharacterProfile, CharacterAlias, ContinuityProposal, OverlapDecision, CharacterReferenceItem, PlanRevision, StoryEntity, StoryFactEntity, ReferenceGenerationJob, RecurringOccurrence, RecurringSeries, ProviderPreferences, PlanningRates, CreationReceipt
from ..schemas import NovelCreate, NovelStyleUpdate, CreationAbandon, CreationResolve, ChapterCreate, ChapterBatchCreate, ChapterSourceUpdate, SyntheticSoundCreate, LocalSoundCreate, SoundMetadataWrite, MusicMetadataWrite, ProviderPreferencesWrite, PlanningRatesWrite, CharacterCreate, CharacterUpdate, CharacterReferenceUpdate, ReferenceItemWrite, CharacterProfileWrite, CharacterAliasWrite, Plan, PlanRevisionWrite, JobCreate, BatchJobCreate, RetryRequest, StoryFactWrite, StoryFactUpdate, OverlapDecisionWrite, StoryEntityCreate, StoryEntityLinkWrite, ProposalAccept
from ..schemas import MAX_CHAPTER_NUMBER
from ..providers.director import configured_director, abridge_plan, IndexedAnnotations, validate_indexed_batch, preserves_full_source
from ..agents.director.director import DirectorInputLimitError, MAX_OFFLINE_SEGMENTS
from ..providers.voice import configured_voice_settings, effective_piper_revision, voice_provider
from ..providers.elevenlabs_voice import DIRECT_PREFIX, resolve_voice_id
from ..providers.runpod_voice import DIRECT_PREFIX as RUNPOD_VOICE_PREFIX, resolve_voice_id as resolve_runpod_voice_id
from ..providers.openai_realtime_speech import DIRECT_PREFIX as OPENAI_VOICE_PREFIX, resolve_voice_id as resolve_openai_voice_id, VOICES as OPENAI_BUILTIN_VOICES
from ..agents.continuity.memory import context_for_chapter, possible_overlaps, pair_signature
from ..agents.continuity.extraction import configured_extractor, validate_sources
from ..jobs.state import matches_plan
from ..jobs.provider_limits import provider_slot
from ..jobs.locks import cross_process_cache_lock
from ..providers.media import VOICES, speech
from ..providers.image import configured_image_settings, comfy_seed
from ..services.music import store_music
from ..services.sound_synthesis import synthesize_sound
from ..providers.sound.local_http import LocalSoundRecipe, SoundSubmissionUncertain, UNCERTAIN_SOUND_MESSAGE, SoundCacheDamaged, DAMAGED_SOUND_MESSAGE, configured_recipe, generate_cached
from ..services.images import store_image
from ..services.image_integrity import snapshot_image_hashes
from ..services.cache_integrity import ensure_cache_integrity, ensure_missing_cache_may_be_created
from ..services.audio_integrity import used_audio_paths, snapshot_audio_hashes
from ..services.animation import validate_parallax_dimensions
from ..services.reference_conditioning import snapshot_references
from ..services.characters import name_index, normalize_name, suggest_characters, suggest_story_entities
from ..services.creation_receipts import begin_creation, save_receipt, receipt_resources
from ..services.timeline.projection import project_plan
from ..services.timeline.document import TimelineDocument, document_from_plan, apply_document
from ..services.timeline.multitrack import MultiTrackDocument, multitrack_from_plan, apply_multitrack
from ..services.timeline.edit import TimelineWrite, apply_edits, VisualEdit, SoundEdit
from ..services.provider_status import provider_status
from ..services.provider_preferences import selections as provider_selections
from ..services.costing.planning import rates_for, estimate as planning_estimate
from ..services.storage import measure as measure_storage
from ..services.animation_planning import AnimationEstimateRequest, estimate as estimate_animation
from ..providers.video import capabilities as video_capabilities
from ..providers.video.local_http import configured_local_video
from ..providers.video.lip_sync import configured_lip_sync
from ..services.imports import read_chapter, read_epub_preview, read_text_preview, read_pdf_preview
from ..services.costing.budget import dollars_to_micros, configured_monthly_limit, monthly_reserved, month_start, paid_generation_enabled
from ..services.costing.voice import paid_voice_quote_for_chapter
from ..services.costing.director import configured_runpod_director, configured_openai_director, configured_anthropic_director, estimate_runpod_director
from ..services.costing.video import estimate_hailuo
from ..services.recurring import router as recurring_router, validate_occurrence_snapshot

from .autopilot import router as autopilot_router
from .voice_cloning import router as voice_cloning_router
from .video_voice_samples import router as video_voice_samples_router
from .video_references import router as video_references_router
from .video_transcriptions import router as video_transcriptions_router

app = FastAPI(title='NovelStudio AI', version='0.1.0')
app.include_router(autopilot_router)
app.include_router(recurring_router)
app.include_router(voice_cloning_router)
app.include_router(video_voice_samples_router)
app.include_router(video_references_router)
app.include_router(video_transcriptions_router)

def allowed_browser_hosts():
    hosts = {'localhost', '127.0.0.1', '::1'}
    address = os.environ.get('NOVELSTUDIO_LAN_IP', '')
    if address:
        try:
            ip = ipaddress.ip_address(address)
            if ip.is_private and not ip.is_unspecified: hosts.add(str(ip))
        except ValueError:
            pass
    # Trust only the explicitly configured machine name, not the entire tailnet DNS namespace.
    tailscale_host = os.environ.get('NOVELSTUDIO_TAILSCALE_HOST', '').strip().lower().rstrip('.')
    if len(tailscale_host) <= 253 and re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){2,}ts\.net', tailscale_host):
        hosts.add(tailscale_host)
    return hosts

def local_browser_origin(origin: str) -> bool:
    """Accept local browser origins without trusting arbitrary DNS names."""
    try:
        parsed = urlsplit(origin)
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            return False
        return (parsed.scheme in ('http', 'https') and parsed.hostname in allowed_browser_hosts()
                and not parsed.username and not parsed.password and parsed.path == ''
                and not parsed.query and not parsed.fragment)
    except ValueError:
        return False

def local_host_header(headers) -> bool:
    """Reject non-loopback Host values, including DNS-rebinding names."""
    values = headers.getlist('host')
    if len(values) != 1 or any(char in values[0] for char in '/?#@'):
        return False
    try:
        parsed = urlsplit('http://' + values[0])
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            return False
        return (parsed.hostname in allowed_browser_hosts()
                and parsed.path == '' and not parsed.query and not parsed.fragment)
    except ValueError:
        return False

@app.middleware('http')
async def reject_remote_browser_origins(request: Request, call_next):
    if not local_host_header(request.headers):
        return JSONResponse(status_code=400, content={'detail':'Host is not allowed'})
    origin = request.headers.get('origin')
    if origin is not None and not local_browser_origin(origin):
        return JSONResponse(status_code=403, content={'detail':'Browser origin is not allowed'})
    return await call_next(request)

@app.exception_handler(RequestValidationError)
async def validation_errors(request: Request, exc: RequestValidationError):
    if request.url.path in ('/api/providers/preferences', '/api/pricing/planning-rates'):
        # Do not echo accidental credentials in a rejected configuration body.
        return JSONResponse(status_code=422, content={'detail':'Invalid non-secret provider configuration'})
    return await request_validation_exception_handler(request, exc)
app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'], allow_methods=['*'], allow_headers=['*'])
def obj(x):
    result = {c.name: getattr(x, c.name) for c in x.__table__.columns if c.name not in ('plan_snapshot', 'voices_snapshot', 'voice_rates_snapshot', 'voice_config', 'voice_overrides_snapshot', 'animation_snapshot', 'lease_owner', 'image_config', 'sound_snapshot', 'sound_metadata_snapshot', 'music_metadata_snapshot', 'regenerated_sounds', 'image_assets_snapshot', 'image_hashes_snapshot', 'audio_hashes_snapshot', 'reference_snapshot', 'approved_estimate_token', 'normalized_subject', 'normalized_content', 'creation_marker', 'retry_marker')}
    for field in ('scheduled_at','approval_expires_at','lease_heartbeat','lease_expires'):
        if result.get(field) is not None: result[field] = result[field].replace(tzinfo=timezone.utc)
    return result
def normalized_plan_json(value):
    if not value: return value
    try: return Plan.model_validate_json(value).model_dump_json()
    except ValueError: return value

def require(db, cls, id):
    item = db.get(cls, id)
    if not item: raise HTTPException(404, f'{cls.__name__} not found')
    return item
@app.get('/api/health')
def health():
    with Session() as db: preferences = provider_selections(db)
    return {'status':'ok', 'providers': {'director':preferences['director'] or os.environ.get('DIRECTOR_PROVIDER', 'mock'), 'voice':preferences['voice'] or os.environ.get('VOICE_PROVIDER', 'system'), 'image':preferences['image'] or os.environ.get('IMAGE_PROVIDER', 'mock'), 'paid_generation':'enabled' if paid_generation_enabled() else 'disabled', 'video':preferences['video'] or os.environ.get('VIDEO_PROVIDER', 'none'), 'sound':'uploaded, local, or paid ElevenLabs effects'}}
@app.get('/api/providers/status')
def check_provider_status():
    with Session() as db: preferences = provider_selections(db)
    return provider_status(preferences)

@app.get('/api/providers/preferences')
def get_provider_preferences():
    with Session() as db:
        row = db.get(ProviderPreferences, 1)
        return {**provider_selections(db), 'revision': row.revision if row else 0}

@app.put('/api/providers/preferences')
def update_provider_preferences(data: ProviderPreferencesWrite):
    # Persist only non-secret selections and endpoint/model identifiers.
    # Credentials and pricing remain backend-only; validation makes no provider calls.
    try:
        local = data.local_config.model_dump()
        if data.director: configured_director(data.director, local)
        if local['continuity_provider']: configured_extractor(local)
        if data.voice: configured_voice_settings(data.voice, local)
        if data.image: configured_image_settings(data.image, local)
        if data.video: configured_local_video(data.video, local)
        if data.lip_sync: configured_lip_sync(data.lip_sync, local)
    except (ValueError, OSError) as exc:
        raise HTTPException(400, 'Provider selection is not configured; check backend model, endpoint and voice settings') from exc
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        row = db.get(ProviderPreferences, 1)
        if data.expected_revision is not None and data.expected_revision != (row.revision if row else 0):
            raise HTTPException(409, 'Provider choices changed in another session; reload before saving')
        if not row: row = ProviderPreferences(id=1); db.add(row)
        for key in ('director', 'voice', 'image', 'video', 'lip_sync'): setattr(row, key, getattr(data, key))
        row.local_config = data.local_config.model_dump_json()
        row.revision = (row.revision or 0) + 1
        db.commit(); return {**provider_selections(db), 'revision': row.revision}
@app.get('/api/providers/capabilities')
def image_capabilities():
    with Session() as db: preferences = provider_selections(db)
    provider = (preferences['image'] or os.environ.get('IMAGE_PROVIDER', 'mock')).lower()
    # Capability describes the implementation, not a live connectivity or quality check.
    return {'image_provider':provider,
            'director':{'local_chat':'configured' if (preferences['director'] or os.environ.get('DIRECTOR_PROVIDER')) == 'local_chat' else 'optional', 'runpod':'paid analysis; live compatibility unverified', 'openai':'paid analysis; live compatibility unverified', 'anthropic':'paid analysis; live compatibility unverified', 'other_paid_providers':'unavailable'},
            'voice':{'configured_provider':preferences['voice'] or os.environ.get('VOICE_PROVIDER', 'system'), 'local_http':'optional; external local service required', 'piper':'optional; separate executable and voice models required', 'openai':'unavailable', 'openai_realtime':'paid episodes and previews; live compatibility unverified', 'elevenlabs':'paid episodes and previews; live compatibility unverified','runpod_voice':'paid episodes and previews; live compatibility unverified'},
            'video':video_capabilities(preferences),
            'sound':{'procedural':'implemented', 'local_http':'optional; external local service required', 'elevenlabs':'paid library effects; live compatibility unverified'},
            'music':{'authorized_uploads':'implemented', 'licensed_catalog':'unavailable; licensing terms not configured'},
            'image_details':{'seed_supported':provider in ('comfyui', 'runpod'), 'paid_generation':'enabled' if paid_generation_enabled() else 'disabled'},
            'reference_conditioning':{'supported':provider in ('comfyui', 'runpod'),
                'workflow':'comfyui-img2img-v1' if provider in ('comfyui', 'runpod') else None,
                'verification':'simulated-only' if provider in ('comfyui', 'runpod') else 'unavailable'},
            'reference_sheet_generation':{'supported':provider in ('mock','comfyui'),
                'mock':provider == 'mock', 'verification':'simulated-only' if provider in ('mock','comfyui') else 'unavailable'}}

@app.get('/api/novels')
def novels():
    with Session() as db: return [obj(x) for x in db.scalars(select(Novel).order_by(Novel.id.desc()))]
@app.post('/api/novels', status_code=201)
def create_novel(data: NovelCreate, idempotency_key: UUID | None = Header(default=None, alias='Idempotency-Key')):
    with Session() as db:
        payload=data.model_dump(); receipt=begin_creation(db,idempotency_key,'novel',payload)
        if receipt: return obj(receipt_resources(db,receipt)[0])
        x = Novel(**payload,creation_marker=str(idempotency_key) if idempotency_key else None); db.add(x); db.flush()
        save_receipt(db,idempotency_key,'novel',payload,[x.id]); db.commit(); return obj(x)

@app.get('/api/creation-receipts/{token}')
def creation_receipt(token: UUID):
    with Session() as db:
        receipt=db.get(CreationReceipt,str(token))
        if not receipt:
            return JSONResponse(status_code=404,content={'code':'receipt_not_found','detail':'No committed creation receipt was found; the operation may still be processing'},headers={'Cache-Control':'no-store'})
        if receipt.fingerprint=='':
            return JSONResponse({'status':'abandoned','scope':receipt.scope,'resource_ids':[]},headers={'Cache-Control':'no-store'})
        try: records=receipt_resources(db,receipt)
        except HTTPException as exc:
            if exc.status_code!=410: raise
            return JSONResponse(status_code=410,content={'code':'receipt_unverifiable','detail':'The created records cannot be verified; manual review is required'},headers={'Cache-Control':'no-store'})
        return JSONResponse({'status':'committed','scope':receipt.scope,'resource_ids':[record.id for record in records]},headers={'Cache-Control':'no-store'})

@app.post('/api/creation-receipts/{token}/abandon')
def abandon_creation(token: UUID, data: CreationAbandon):
    with Session() as db:
        # The tombstone and creation use the same write lock. A delayed import
        # must observe the tombstone before creating any records.
        db.execute(text('BEGIN IMMEDIATE'))
        receipt=db.get(CreationReceipt,str(token))
        if receipt:
            if receipt.scope!=data.scope: raise HTTPException(409,'This operation key belongs to another scope')
            if receipt.fingerprint!='': raise HTTPException(409,'This operation has already completed; refresh the created records')
        else:
            db.add(CreationReceipt(token=str(token),scope=data.scope,fingerprint='',resource_ids='[]'))
            db.commit()
        return {'status':'abandoned','scope':data.scope,'resource_ids':[]}

@app.post('/api/creation-receipts/{token}/resolve-unverified')
def resolve_unverified_creation(token: UUID, data: CreationResolve):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        receipt=db.get(CreationReceipt,str(token))
        if not receipt: raise HTTPException(404,'Creation receipt not found')
        if receipt.scope!=data.scope: raise HTTPException(409,'This operation key belongs to another scope')
        if receipt.fingerprint=='': return {'status':'abandoned','scope':data.scope,'resource_ids':[]}
        try: receipt_resources(db,receipt)
        except HTTPException as exc:
            if exc.status_code!=410: raise
        else:
            raise HTTPException(409,'This operation is verifiable; refresh the created records instead')
        # The caller explicitly reviewed the records; preserve the token as a
        # tombstone so a delayed keyed request cannot create anything later.
        receipt.fingerprint='';receipt.resource_ids='[]';db.commit()
        return {'status':'abandoned','scope':data.scope,'resource_ids':[]}

@app.patch('/api/novels/{novel_id}/style')
def update_novel_style(novel_id: int, data: NovelStyleUpdate):
    with Session() as db:
        novel = require(db, Novel, novel_id)
        novel.style = data.style; db.commit(); return obj(novel)
@app.post('/api/novels/{novel_id}/music')
async def upload_music(novel_id: int, file: UploadFile = File(...)):
    with Session() as db: require(db, Novel, novel_id)
    path = await store_music(novel_id, file)
    with Session() as db:
        novel = require(db, Novel, novel_id); novel.music_path = path; novel.music_metadata = '{}'; db.commit(); return obj(novel)

@app.put('/api/novels/{novel_id}/music/metadata')
def update_music_metadata(novel_id: int, data: MusicMetadataWrite):
    with Session() as db:
        novel = require(db, Novel, novel_id)
        if not novel.music_path or novel.music_path != data.expected_music_path:
            raise HTTPException(409, 'The background track changed; reload before saving its notes')
        novel.music_metadata = json.dumps(data.model_dump(exclude={'expected_music_path'}), ensure_ascii=False)
        db.commit(); return obj(novel)

@app.delete('/api/novels/{novel_id}/music')
def remove_music(novel_id: int):
    # Retain content-addressed files so old jobs remain reproducible.
    with Session() as db:
        novel = require(db, Novel, novel_id); novel.music_path = None; novel.music_metadata = '{}'; db.commit(); return obj(novel)

@app.get('/api/novels/{novel_id}/sounds')
def sound_library(novel_id: int):
    with Session() as db:
        require(db, Novel, novel_id)
        return [obj(sound) for sound in db.scalars(select(SoundAsset).where(SoundAsset.novel_id == novel_id).order_by(SoundAsset.id.desc()))]

@app.post('/api/novels/{novel_id}/sounds', status_code=201)
async def upload_sound(novel_id: int, file: UploadFile = File(...), name: str = Form(..., min_length=1, max_length=200)):
    name = name.strip()
    if not name: raise HTTPException(400, 'Sound effect name cannot be blank')
    with Session() as db: require(db, Novel, novel_id)
    path = await store_music(novel_id, file, kind='sounds')
    with Session() as db:
        require(db, Novel, novel_id)
        sound = SoundAsset(novel_id=novel_id, name=name, path=path)
        db.add(sound); db.commit(); return obj(sound)

@app.post('/api/novels/{novel_id}/sounds/synthesize', status_code=201)
def create_synthetic_sound(novel_id: int, data: SyntheticSoundCreate):
    with Session() as db: require(db, Novel, novel_id)
    path, config = synthesize_sound(novel_id, data.kind, data.duration, data.seed)
    with Session() as db:
        require(db, Novel, novel_id)
        sound = SoundAsset(novel_id=novel_id, name=data.name, path=path, source_type='procedural', generation_json=config)
        db.add(sound); db.commit(); return obj(sound)

@app.get('/api/sound-provider')
def sound_provider_status():
    with Session() as db: preferences = provider_selections(db)
    try:
        configured_recipe('configuration check', 1, 0, preferences['local_config'])
    except (RuntimeError, ValueError):
        return {'available':False, 'detail':'Local sound configuration is invalid or incomplete; check the backend settings.'}
    return {'available':True, 'detail':'Local sound service configured; connectivity and model quality have not been checked.'}

@app.post('/api/novels/{novel_id}/sounds/generate-local', status_code=201)
def create_local_sound(novel_id: int, data: LocalSoundCreate):
    with Session() as db:
        require(db, Novel, novel_id)
        preferences = provider_selections(db)
    try:
        recipe=configured_recipe(data.prompt,data.duration,data.seed,preferences['local_config'])
        with provider_slot('sound'):
            path=generate_cached(novel_id,recipe,'library',lambda:None)
    except SoundSubmissionUncertain as exc:
        raise HTTPException(409, UNCERTAIN_SOUND_MESSAGE) from exc
    except SoundCacheDamaged as exc:
        raise HTTPException(409, DAMAGED_SOUND_MESSAGE) from exc
    except Exception as exc:
        logging.warning('Local sound generation failed: %s', type(exc).__name__)
        raise HTTPException(503, 'Local sound generation failed; check the provider configuration and backend logs.') from exc
    with Session() as db:
        require(db, Novel, novel_id)
        sound=SoundAsset(novel_id=novel_id,name=data.name,path=path,source_type='local_http',generation_json=recipe.model_dump_json())
        db.add(sound); db.commit(); return obj(sound)

class PaidSoundInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1, max_length=2000)
    duration: float = Field(ge=0.5, le=30, allow_inf_nan=False)

    @field_validator('name', 'prompt')
    @classmethod
    def clean_sound_text(cls, value):
        value=value.strip()
        if not value: raise ValueError('Name and prompt cannot be blank')
        return value

class PaidSoundCreate(PaidSoundInput):
    estimate_token: str = Field(pattern=r'^[0-9a-f]{64}$')
    max_cost: Decimal = Field(ge=0, le=1000000, max_digits=13, decimal_places=6)
    paid_confirmed: bool = False

def paid_sound_quote(db, novel_id: int, data: PaidSoundInput):
    require(db, Novel, novel_id)
    try:
        price=dollars_to_micros(os.environ.get('ELEVENLABS_SOUND_ESTIMATE_PER_REQUEST_USD','0'))
        limit=configured_monthly_limit()
        if price<=0: raise ValueError('A positive sound estimate is required')
    except ValueError as exc:
        raise HTTPException(400, 'Configure a positive ElevenLabs sound request estimate and monthly budget on the backend.') from exc
    binding={'novel_id':novel_id,'name':data.name,'prompt':data.prompt,'duration':data.duration,
             'model':'eleven_text_to_sound_v3','estimate_micros':price,'monthly_limit':limit}
    token=hashlib.sha256(json.dumps(binding,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
    return {'estimate_token':token,'estimate_micros':price,'monthly_limit_micros':limit,
            'monthly_reserved_micros':monthly_reserved(db)}

@app.post('/api/novels/{novel_id}/sounds/paid-estimate')
def paid_sound_estimate(novel_id: int, data: PaidSoundInput):
    with Session() as db: return paid_sound_quote(db,novel_id,data)

def paid_sound_result(attempt):
    return {'token':attempt.token,'novel_id':attempt.novel_id,'status':attempt.status,
            'estimate_micros':attempt.estimate_micros,'sound_id':attempt.sound_id,
            'created_at':attempt.created_at.replace(tzinfo=timezone.utc).isoformat()}

@app.get('/api/paid-sound-attempts/{token}')
def paid_sound_status(token: UUID):
    with Session() as db:
        attempt=db.get(PaidSoundAttempt,str(token))
        if not attempt: raise HTTPException(404,'Sound request not found')
        return paid_sound_result(attempt)

@app.get('/api/novels/{novel_id}/sounds/paid-attempts')
def recent_paid_sound_attempts(novel_id: int):
    with Session() as db:
        require(db,Novel,novel_id)
        attempts=db.scalars(select(PaidSoundAttempt).where(PaidSoundAttempt.novel_id==novel_id)
            .order_by(PaidSoundAttempt.created_at.desc(),PaidSoundAttempt.token.desc()).limit(20))
        return [paid_sound_result(attempt) for attempt in attempts]

@app.post('/api/novels/{novel_id}/sounds/generate-paid')
def create_paid_sound(novel_id: int, data: PaidSoundCreate, idempotency_key: UUID = Header(alias='Idempotency-Key')):
    from ..providers.sound.elevenlabs import ElevenLabsSoundProvider
    token=str(idempotency_key)
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        existing=db.get(PaidSoundAttempt,token)
        if existing:
            if existing.novel_id != novel_id or existing.estimate_token != data.estimate_token:
                raise HTTPException(409,'This recovery key belongs to another sound request')
            return paid_sound_result(existing)
        active=db.scalar(select(PaidSoundAttempt.token).where(PaidSoundAttempt.novel_id==novel_id,
            PaidSoundAttempt.status=='intent',PaidSoundAttempt.reviewed_at.is_(None)).limit(1))
        if active: raise HTTPException(409,'Another sound request for this novel may still be running. Check its history and provider status before starting another.')
        if not paid_generation_enabled(): raise HTTPException(403,'Paid generation is disabled in backend configuration')
        if not data.paid_confirmed: raise HTTPException(400,'Confirm the paid sound after reviewing its estimate')
        if not os.environ.get('ELEVENLABS_API_KEY'): raise HTTPException(400,'Configure the ElevenLabs credential on the backend')
        quote=paid_sound_quote(db,novel_id,data)
        if data.estimate_token != quote['estimate_token']: raise HTTPException(409,'Sound settings changed; review a new estimate')
        if dollars_to_micros(data.max_cost)<quote['estimate_micros']: raise HTTPException(400,'Sound limit is below the estimate')
        if quote['monthly_reserved_micros']+quote['estimate_micros']>quote['monthly_limit_micros']:
            raise HTTPException(400,'Monthly reservation limit is too low for this sound')
        db.add(PaidSoundAttempt(token=token,novel_id=novel_id,estimate_token=quote['estimate_token'],
                                estimate_micros=quote['estimate_micros'],status='intent'))
        db.commit()
    folder=ROOT/'novels'/str(novel_id)/'sounds'; temporary=None
    try:
        if any(p.is_symlink() for p in (ROOT/'novels',folder.parent,folder)):
            raise RuntimeError('Sound storage is unavailable')
        folder.mkdir(parents=True,exist_ok=True)
        if not folder.resolve().is_relative_to(ROOT.resolve()): raise RuntimeError('Sound storage is unavailable')
        target=folder/('paid-'+token+'.wav')
        if target.exists() or target.is_symlink(): raise RuntimeError('Sound storage already exists')
        with tempfile.NamedTemporaryFile(dir=folder,prefix='.paid-sound-',suffix='.wav',delete=False) as handle:
            temporary=Path(handle.name)
        temporary.unlink()
        with provider_slot('sound'):
            ElevenLabsSoundProvider().generate(data.prompt,data.duration,temporary,lambda:True,lambda:None)
        os.link(temporary,target); temporary.unlink();temporary=None
        with Session() as db:
            require(db,Novel,novel_id)
            sound=SoundAsset(novel_id=novel_id,name=data.name,path=str(target.relative_to(ROOT)),source_type='elevenlabs',
                generation_json=json.dumps({'prompt':data.prompt,'duration':data.duration,'model':'eleven_text_to_sound_v3'}),
                creator='ElevenLabs',source_description='Generated sound effect')
            db.add(sound);db.flush()
            attempt=db.get(PaidSoundAttempt,token);attempt.status='completed';attempt.sound_id=sound.id;attempt.reviewed_at=None
            db.commit();return paid_sound_result(attempt)
    except Exception as exc:
        logging.warning('Paid sound generation failed: %s',type(exc).__name__)
        with Session() as db:
            attempt=db.get(PaidSoundAttempt,token)
            if attempt: attempt.status='uncertain';attempt.reviewed_at=None;db.commit()
        raise HTTPException(502,'Sound request outcome may be billable; check its recovery status before retrying.') from exc
    finally:
        if temporary: temporary.unlink(missing_ok=True)

@app.get('/api/sounds/{sound_id}/file')
def sound_file(sound_id: int):
    with Session() as db:
        sound = require(db, SoundAsset, sound_id)
        path = (ROOT / sound.path).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file(): raise HTTPException(404, 'Sound effect file not found')
        return FileResponse(path, filename=path.name, content_disposition_type='inline')

@app.put('/api/novels/{novel_id}/sounds/{sound_id}/metadata')
def update_sound_metadata(novel_id: int, sound_id: int, data: SoundMetadataWrite):
    with Session() as db:
        require(db, Novel, novel_id)
        sound = require(db, SoundAsset, sound_id)
        if sound.novel_id != novel_id: raise HTTPException(404, 'Sound asset not found in this novel')
        for key, value in data.model_dump().items(): setattr(sound, key, value)
        db.commit(); return obj(sound)

@app.get('/api/novels/{novel_id}/images')
def image_library(novel_id: int):
    with Session() as db:
        require(db, Novel, novel_id)
        return [obj(image) for image in db.scalars(select(ImageAsset).where(ImageAsset.novel_id == novel_id).order_by(ImageAsset.id.desc()))]

@app.post('/api/novels/{novel_id}/images', status_code=201)
async def upload_image(novel_id: int, file: UploadFile = File(...), name: str = Form(..., min_length=1, max_length=200)):
    name = name.strip()
    if not name: raise HTTPException(400, 'Illustration name cannot be blank')
    with Session() as db: require(db, Novel, novel_id)
    path = await store_image(novel_id, file)
    with Session() as db:
        require(db, Novel, novel_id)
        image = ImageAsset(novel_id=novel_id, name=name, path=path)
        db.add(image); db.commit(); return obj(image)

class PaidAnimationCandidateRequest(BaseModel):
    scene_id: UUID
    expected_revision: int = Field(ge=0)
    clip_seconds: Literal[6,10]
    estimate_token: str = Field(pattern=r'^[0-9a-f]{64}$')
    max_cost: Decimal = Field(ge=0,le=1000000,max_digits=13,decimal_places=6)
    paid_confirmed: bool = False


def animation_candidate_inputs(db,chapter_id,scene_id,revision,clip_seconds):
    from PIL import Image, UnidentifiedImageError
    from ..providers.runpod_limits import MAX_REFERENCE_BYTES
    chapter=require(db,Chapter,chapter_id)
    if chapter.plan_revision!=revision:raise HTTPException(409,'The plan changed; save and request a new estimate')
    if not chapter.plan:raise HTTPException(400,'Save a production plan first')
    plan=Plan.model_validate_json(chapter.plan);scene=next((item for item in plan.scenes if item.timeline_id==scene_id),None)
    if not scene:raise HTTPException(404,'Scene not found in the saved plan')
    if not scene.image_asset_id:raise HTTPException(400,'Assign and save a scene illustration before creating an animation candidate')
    if not scene.animation_prompt.strip() or len(scene.animation_prompt)>2000:raise HTTPException(400,'Enter an animation direction of up to 2,000 characters')
    if scene.parallax_mask_asset_id or scene.visual_cuts or scene.visual_effects:raise HTTPException(400,'Remove incompatible visual cuts, effects or parallax before animating this scene')
    image=require(db,ImageAsset,scene.image_asset_id)
    if image.novel_id!=chapter.novel_id:raise HTTPException(404,'Scene illustration not found')
    path=ROOT/image.path
    if path.is_symlink() or not path.resolve().is_relative_to(ROOT.resolve()) or not path.is_file():raise HTTPException(400,'Scene illustration is unavailable')
    try:
        with path.open('rb') as source:content=source.read(MAX_REFERENCE_BYTES+1)
        if not content or len(content)>MAX_REFERENCE_BYTES:raise ValueError('Invalid size')
        with Image.open(io.BytesIO(content)) as picture:
            if picture.format!='PNG' or picture.width*picture.height>16777216 or min(picture.width,picture.height)<300 or not 0.4<=picture.width/picture.height<=2.5:raise ValueError('Invalid dimensions')
            picture.verify()
    except (OSError,ValueError,UnidentifiedImageError,Image.DecompressionBombError) as exc:raise HTTPException(400,'RunPod requires a PNG under 6 MiB with a short side of at least 300 pixels and a compatible aspect ratio') from exc
    prefs=provider_selections(db)
    try:settings=configured_local_video(prefs['video'],prefs['local_config']);limit=configured_monthly_limit()
    except (ValueError,TypeError) as exc:raise HTTPException(400,'Check RunPod video pricing and monthly budget settings') from exc
    if not settings or settings.provider!='runpod_hailuo':raise HTTPException(400,'Select and configure RunPod Hailuo video generation')
    price=settings.price_6s_micros if clip_seconds==6 else settings.price_10s_micros
    binding={'chapter_id':chapter_id,'scene_id':str(scene_id),'plan_revision':revision,'image_asset_id':image.id,
             'image_sha256':hashlib.sha256(content).hexdigest(),'prompt':scene.animation_prompt,'clip_seconds':clip_seconds,
             'settings':settings.model_dump(mode='json'),'monthly_limit_micros':limit}
    quote=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return chapter,content,binding,quote,price


def public_animation_candidate(attempt):
    data=json.loads(attempt.request_json)
    path=ROOT/attempt.output_path if attempt.output_path else None
    available=bool(attempt.status=='completed' and path and not path.is_symlink() and path.is_file() and path.resolve().is_relative_to(ROOT.resolve()))
    return {'token':attempt.token,'chapter_id':attempt.chapter_id,'scene_id':attempt.scene_id,'plan_revision':attempt.plan_revision,
            'provider':'runpod_hailuo','status':attempt.status,'clip_seconds':data['clip_seconds'],'remote_id':attempt.remote_id,
            'estimate_micros':attempt.estimate_micros,'confirmed_micros':attempt.confirmed_micros,
            'recovery_in_progress':bool(attempt.recovery_until and attempt.recovery_until>datetime.now(timezone.utc).replace(tzinfo=None)),
            'preview_available':available,
            'note':'Provider charges may differ from estimates.'}

@app.get('/api/chapters/{chapter_id}/paid-animation-candidates/estimate')
def estimate_paid_animation_candidate(chapter_id:int,scene_id:UUID,expected_revision:int=Query(ge=0),clip_seconds:int=Query(default=6,ge=6,le=10)):
    if clip_seconds not in (6,10):raise HTTPException(400,'Choose a 6- or 10-second clip')
    with Session() as db:
        _,_,binding,token,price=animation_candidate_inputs(db,chapter_id,scene_id,expected_revision,clip_seconds)
        return {'estimate_token':token,'estimate_micros':price,'monthly_limit_micros':binding['monthly_limit_micros'],
                'monthly_reserved_micros':monthly_reserved(db),'provider':'runpod_hailuo','clip_seconds':clip_seconds,
                'note':'This is an estimate; provider and infrastructure charges may differ.'}

@app.get('/api/paid-animation-candidates/{token}')
def get_paid_animation_candidate(token:UUID):
    with Session() as db:
        attempt=db.get(PaidAnimationCandidateAttempt,str(token))
        if not attempt:raise HTTPException(404,'Animation candidate not found')
        return public_animation_candidate(attempt)

@app.get('/api/paid-animation-candidates/{token}/video')
def paid_animation_candidate_video(token:UUID):
    with Session() as db:
        attempt=db.get(PaidAnimationCandidateAttempt,str(token))
        if not attempt or attempt.status!='completed' or not attempt.output_path or not attempt.output_sha256:raise HTTPException(404,'Completed animation candidate not found')
        path=ROOT/attempt.output_path
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT.resolve()) or not path.is_file():raise HTTPException(404,'Animation candidate is unavailable')
        try:
            if path.stat().st_size>100*1024*1024 or hashlib.sha256(path.read_bytes()).hexdigest()!=attempt.output_sha256:raise ValueError('Changed candidate')
        except (OSError,ValueError) as exc:raise HTTPException(409,'Animation candidate is unavailable or changed') from exc
    return FileResponse(path,media_type='video/mp4',filename='animation-candidate.mp4',content_disposition_type='inline')

def finish_animation_candidate(token:str,temporary:Path,owner:str|None=None):
    from ..providers.video.local_http import probe_video
    with Session() as db:
        current=db.get(PaidAnimationCandidateAttempt,token)
        if not current:raise RuntimeError('Candidate state is unavailable')
        seconds=json.loads(current.request_json)['clip_seconds']
    probe_video(temporary,seconds,upper_tolerance=0.15)
    if temporary.is_symlink() or not temporary.is_file() or temporary.stat().st_size>100*1024*1024:raise ValueError('Animation candidate is unavailable or too large')
    digest=hashlib.sha256(temporary.read_bytes()).hexdigest();folder=ROOT/'animation-candidates'/token;target=folder/'candidate.mp4'
    if folder.is_symlink() or target.is_symlink() or not folder.resolve().is_relative_to(ROOT.resolve()):raise RuntimeError('Candidate storage is unavailable')
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'));current=db.get(PaidAnimationCandidateAttempt,token)
        if not current or (owner is None and current.status not in ('intent','submitted')) or (owner is not None and (current.status!='recovering' or current.recovery_owner!=owner)):
            raise RuntimeError('Candidate state changed')
        if target.exists():
            if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest()!=digest:raise RuntimeError('Existing candidate output differs; review storage')
        else:temporary.replace(target)
        current.output_path=str(target.relative_to(ROOT));current.output_sha256=digest;current.status='completed';current.recovery_owner=None;current.recovery_until=None
        db.commit();return public_animation_candidate(current)

@app.post('/api/chapters/{chapter_id}/paid-animation-candidates',status_code=202)
def start_paid_animation_candidate(chapter_id:int,data:PaidAnimationCandidateRequest,idempotency_key:UUID=Header(alias='Idempotency-Key')):
    from ..providers.video.runpod_hailuo import RunpodHailuoProvider
    token=str(idempotency_key)
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'));previous=db.get(PaidAnimationCandidateAttempt,token)
        if previous:
            if previous.chapter_id!=chapter_id or previous.scene_id!=str(data.scene_id) or previous.plan_revision!=data.expected_revision or previous.estimate_token!=data.estimate_token:
                raise HTTPException(409,'This recovery key was used for different candidate inputs')
            return public_animation_candidate(previous)
        if not data.paid_confirmed:raise HTTPException(400,'Review and explicitly confirm the animation estimate')
        if not paid_generation_enabled():raise HTTPException(403,'Paid generation is disabled')
        if not os.environ.get('RUNPOD_API_KEY'):raise HTTPException(400,'Configure the RunPod credential on the backend')
        _,content,binding,quote,price=animation_candidate_inputs(db,chapter_id,data.scene_id,data.expected_revision,data.clip_seconds)
        if quote!=data.estimate_token:raise HTTPException(409,'Candidate inputs or pricing changed; request a new estimate')
        if dollars_to_micros(data.max_cost)<price:raise HTTPException(400,'Candidate limit is below its estimate')
        if monthly_reserved(db)+price>binding['monthly_limit_micros']:raise HTTPException(400,'Monthly reservation limit is too low')
        attempt=PaidAnimationCandidateAttempt(token=token,chapter_id=chapter_id,scene_id=str(data.scene_id),plan_revision=data.expected_revision,
            estimate_token=quote,estimate_micros=price,monthly_limit_micros=binding['monthly_limit_micros'],request_json=json.dumps(binding),status='intent',recovery_owner=token,recovery_until=datetime.now(timezone.utc).replace(tzinfo=None)+timedelta(minutes=20))
        db.add(attempt);db.commit()
    parent=ROOT/'animation-candidates';folder=parent/token;owned=False
    try:
        parent.mkdir(parents=True,exist_ok=True)
        if parent.is_symlink():raise RuntimeError('Candidate storage is unavailable')
        folder.mkdir(exist_ok=False);owned=True
        source=folder/'input.png';source.write_bytes(content);temporary=folder/'candidate.tmp.mp4'
        def authorize():
            with Session() as db:
                current=db.get(PaidAnimationCandidateAttempt,token)
                if not current or current.status!='intent' or not paid_generation_enabled():raise RuntimeError('Candidate authorization is unavailable')
                if monthly_reserved(db)>min(configured_monthly_limit(),current.monthly_limit_micros):raise RuntimeError('Monthly reservation limit changed')
                return True
        def submitted(remote_id):
            with Session() as db:
                current=db.get(PaidAnimationCandidateAttempt,token)
                if not current or current.remote_id:raise RuntimeError('Candidate submission state changed')
                current.remote_id=remote_id;current.status='submitted';db.commit()
        def response(metadata):
            value=metadata.get('cost')
            if value is None:return
            try:amount=dollars_to_micros(value)
            except ValueError:return
            with Session() as db:
                current=db.get(PaidAnimationCandidateAttempt,token)
                if current and current.confirmed_micros is None:current.confirmed_micros=amount;db.commit()
        with provider_slot('video'):
            (RunpodHailuoProvider() if binding.get('settings',{}).get('go_fast',True) else RunpodHailuoProvider(go_fast=False)).generate(source,binding['prompt'],data.clip_seconds,temporary,lambda:None,authorize=authorize,on_submitted=submitted,on_response=response)
        return finish_animation_candidate(token,temporary)
    except Exception as exc:
        logging.warning('Paid animation candidate failed: %s',type(exc).__name__)
        with Session() as db:
            current=db.get(PaidAnimationCandidateAttempt,token)
            if current and current.status in ('intent','submitted') and current.recovery_owner==token:
                current.status='uncertain';current.recovery_owner=None;current.recovery_until=None;db.commit()
        raise HTTPException(502,'Animation request may be billable. Check its recovery record and provider history; it will not be resubmitted automatically.') from exc
    finally:
        if owned:(folder/'candidate.tmp.mp4').unlink(missing_ok=True)

@app.post('/api/paid-animation-candidates/{token}/resume')
def resume_paid_animation_candidate(token:UUID):
    """Poll a recorded RunPod animation job, never creating a new submission."""
    from ..providers.video.runpod_hailuo import RunpodHailuoProvider
    key=str(token);owner=str(uuid4());now=datetime.now(timezone.utc).replace(tzinfo=None)
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'));attempt=db.get(PaidAnimationCandidateAttempt,key)
        if not attempt:raise HTTPException(404,'Animation candidate not found')
        if attempt.status=='completed':return public_animation_candidate(attempt)
        if not attempt.remote_id:raise HTTPException(409,'No recoverable RunPod job ID is available; check provider history before starting another request')
        if attempt.status not in ('submitted','uncertain','recovering'):raise HTTPException(409,'This candidate is not available for retrieval')
        if attempt.recovery_until and attempt.recovery_until>now:raise HTTPException(409,'Candidate retrieval is already running')
        if not paid_generation_enabled() or not os.environ.get('RUNPOD_API_KEY'):raise HTTPException(403,'Enable the configured RunPod provider before retrieving this existing job')
        binding=json.loads(attempt.request_json);remote_id=attempt.remote_id
        attempt.status='recovering';attempt.recovery_owner=owner;attempt.recovery_until=now+timedelta(minutes=20);attempt.reviewed_at=None;db.commit()
    folder=ROOT/'animation-candidates'/key;temporary=None
    try:
        if folder.is_symlink() or not folder.is_dir():raise RuntimeError('Candidate storage is unavailable')
        with tempfile.NamedTemporaryFile(dir=folder,prefix='recover-',suffix='.mp4',delete=False) as output:temporary=Path(output.name)
        temporary.unlink()  # The provider creates the output exclusively.
        def response(metadata):
            value=metadata.get('cost')
            if value is None:return
            try:amount=dollars_to_micros(value)
            except ValueError:return
            with Session() as db:
                current=db.get(PaidAnimationCandidateAttempt,key)
                if current and current.recovery_owner==owner and current.confirmed_micros is None:current.confirmed_micros=amount;db.commit()
        with provider_slot('video'):
            (RunpodHailuoProvider() if binding.get('settings',{}).get('go_fast',True) else RunpodHailuoProvider(go_fast=False)).generate(folder/'input.png',binding['prompt'],binding['clip_seconds'],temporary,lambda:None,remote_id=remote_id,on_response=response)
        return finish_animation_candidate(key,temporary,owner)
    except Exception as exc:
        logging.warning('Animation candidate retrieval failed: %s',type(exc).__name__)
        with Session() as db:
            current=db.get(PaidAnimationCandidateAttempt,key)
            if current and current.recovery_owner==owner and current.status=='recovering':
                current.status='uncertain';current.recovery_owner=None;current.recovery_until=None;db.commit()
        raise HTTPException(502,'Could not retrieve the existing RunPod animation. Its charges may remain uncertain; no new submission was made.') from exc
    finally:
        if temporary:temporary.unlink(missing_ok=True)

class PaidSceneCandidateRequest(BaseModel):
    scene_id: UUID
    expected_revision: int = Field(ge=0)
    estimate_token: str = Field(pattern=r'^[0-9a-f]{64}$')
    max_cost: Decimal = Field(ge=0,le=1000000,max_digits=13,decimal_places=6)
    paid_confirmed: bool = False


def paid_scene_candidate_inputs(db,chapter_id,scene_id,revision):
    chapter=require(db,Chapter,chapter_id)
    if chapter.plan_revision!=revision:raise HTTPException(409,'The plan changed; save and request a new estimate')
    if not chapter.plan:raise HTTPException(400,'Save a production plan first')
    plan=Plan.model_validate_json(chapter.plan)
    scene=next((item for item in plan.scenes if item.timeline_id==scene_id),None)
    if not scene:raise HTTPException(404,'Scene not found in the saved plan')
    prefs=provider_selections(db)
    try:settings=configured_image_settings(prefs['image'],prefs['local_config']);limit=configured_monthly_limit()
    except ValueError as exc:raise HTTPException(400,'Check the image provider and monthly budget configuration') from exc
    if settings.provider not in ('openai','runpod'):raise HTTPException(400,'Select a paid OpenAI or RunPod image provider')
    if not scene.visual_prompt.strip() or len(scene.visual_prompt)>8000:raise HTTPException(400,'The scene image prompt must contain 1 to 8,000 characters')
    if settings.provider=='openai' and scene.reference_item_id is not None:raise HTTPException(400,'OpenAI image generation does not support the selected reference conditioning')
    references=snapshot_references(db,chapter,plan.model_copy(update={'scenes':[scene]}),settings,{0}) if scene.reference_item_id else {}
    reference=references.get(str(scene_id))
    binding={'chapter_id':chapter_id,'scene_id':str(scene_id),'plan_revision':revision,'prompt':scene.visual_prompt,
             'settings':settings.model_dump(mode='json'),'reference':reference,'monthly_limit_micros':limit}
    token=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return chapter,settings,binding,token


def public_scene_candidate(attempt):
    return {'token':attempt.token,'chapter_id':attempt.chapter_id,'scene_id':attempt.scene_id,'plan_revision':attempt.plan_revision,
            'provider':attempt.provider,'status':attempt.status,'asset_id':attempt.asset_id,'remote_id':attempt.remote_id,
            'estimate_micros':attempt.estimate_micros,'recovery_in_progress':bool(attempt.recovery_until and attempt.recovery_until>datetime.now(timezone.utc).replace(tzinfo=None)),'note':'Actual provider charges may differ from the estimate.'}

@app.get('/api/chapters/{chapter_id}/paid-scene-candidates/estimate')
def estimate_paid_scene_candidate(chapter_id:int,scene_id:UUID,expected_revision:int=Query(ge=0)):
    with Session() as db:
        _,settings,binding,token=paid_scene_candidate_inputs(db,chapter_id,scene_id,expected_revision)
        return {'estimate_token':token,'estimate_micros':settings.price_micros,'monthly_limit_micros':binding['monthly_limit_micros'],
                'monthly_reserved_micros':monthly_reserved(db),'provider':settings.provider,
                'note':'This is an estimate; provider and infrastructure charges may differ.'}

@app.get('/api/paid-scene-candidates/{token}')
def get_paid_scene_candidate(token:UUID):
    with Session() as db:
        attempt=db.get(PaidSceneCandidateAttempt,str(token))
        if not attempt:raise HTTPException(404,'Paid candidate not found')
        return public_scene_candidate(attempt)

def save_paid_scene_candidate_output(token:str,temporary:Path,recovery_owner:str|None=None):
    from PIL import Image
    with Session() as db:
        current=db.get(PaidSceneCandidateAttempt,token)
        if not current:raise RuntimeError('Candidate state is unavailable')
        chapter=require(db,Chapter,current.chapter_id);novel_id=chapter.novel_id;scene_id=current.scene_id
    raw=temporary.read_bytes()
    if not raw or len(raw)>20*1024*1024:raise ValueError('Invalid candidate size')
    with Image.open(io.BytesIO(raw)) as source:
        if source.format!='PNG' or source.width*source.height>16777216:raise ValueError('Invalid candidate image')
        source.load();normalized=io.BytesIO();source.convert('RGB').save(normalized,format='PNG');content=normalized.getvalue()
    dest=ROOT/'novels'/str(novel_id)/'illustrations';dest.mkdir(parents=True,exist_ok=True)
    if dest.is_symlink():raise RuntimeError('Illustration storage is unavailable')
    target=dest/(hashlib.sha256(content).hexdigest()+'.png')
    if target.is_symlink():raise RuntimeError('Illustration storage is unavailable')
    with tempfile.NamedTemporaryFile(dir=dest,suffix='.tmp',delete=False) as output:temp=Path(output.name);output.write(content)
    try:temp.replace(target)
    finally:temp.unlink(missing_ok=True)
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'));current=db.get(PaidSceneCandidateAttempt,token)
        if not current or (recovery_owner is None and current.status not in ('intent','submitted')) or (recovery_owner is not None and (current.status!='recovering' or current.recovery_owner!=recovery_owner)):
            raise RuntimeError('Candidate state changed')
        asset=ImageAsset(novel_id=novel_id,name=f'Paid scene candidate {scene_id[:8]}',path=str(target.relative_to(ROOT)))
        db.add(asset);db.flush();current.asset_id=asset.id;current.status='completed';current.recovery_owner=None;current.recovery_until=None
        db.commit();return public_scene_candidate(current)

@app.post('/api/chapters/{chapter_id}/paid-scene-candidates',status_code=202)
def start_paid_scene_candidate(chapter_id:int,data:PaidSceneCandidateRequest,idempotency_key:UUID=Header(alias='Idempotency-Key')):
    from ..providers.image import image_provider, ImageSettings
    token=str(idempotency_key)
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        previous=db.get(PaidSceneCandidateAttempt,token)
        if previous:
            if previous.chapter_id!=chapter_id or previous.scene_id!=str(data.scene_id) or previous.plan_revision!=data.expected_revision or previous.estimate_token!=data.estimate_token:
                raise HTTPException(409,'This recovery key was used for different candidate inputs')
            return public_scene_candidate(previous)
        if not data.paid_confirmed:raise HTTPException(400,'Review and explicitly confirm the paid candidate estimate')
        if not paid_generation_enabled():raise HTTPException(403,'Paid generation is disabled')
        chapter,settings,binding,estimate=paid_scene_candidate_inputs(db,chapter_id,data.scene_id,data.expected_revision)
        if estimate!=data.estimate_token:raise HTTPException(409,'Candidate inputs or pricing changed; request a new estimate')
        if not os.environ.get('OPENAI_API_KEY' if settings.provider=='openai' else 'RUNPOD_API_KEY'):raise HTTPException(400,'Configure the selected image provider credential on the backend')
        if dollars_to_micros(data.max_cost)<settings.price_micros:raise HTTPException(400,'Candidate limit is below its estimate')
        if monthly_reserved(db)+settings.price_micros>binding['monthly_limit_micros']:raise HTTPException(400,'Monthly reservation limit is too low')
        binding['settings']['seed_variant']=idempotency_key.int%1000000000+1
        attempt=PaidSceneCandidateAttempt(token=token,chapter_id=chapter_id,scene_id=str(data.scene_id),plan_revision=data.expected_revision,
            provider=settings.provider,estimate_token=estimate,estimate_micros=settings.price_micros,
            monthly_limit_micros=binding['monthly_limit_micros'],request_json=json.dumps(binding),status='intent',recovery_owner=token,recovery_until=datetime.now(timezone.utc).replace(tzinfo=None)+timedelta(minutes=20))
        db.add(attempt);db.commit();novel_id=chapter.novel_id
    parent=ROOT/'scene-candidates';folder=parent/token;folder_owned=False
    try:
        parent.mkdir(parents=True,exist_ok=True)
        if parent.is_symlink():raise RuntimeError('Candidate storage is unavailable')
        folder.mkdir(exist_ok=False);folder_owned=True
        temporary=folder/'candidate.tmp.png';settings=ImageSettings.model_validate(binding['settings']);reference=binding['reference']
        reference_path=None
        if reference:
            reference_path=(ROOT/reference['path']).resolve()
            if not reference_path.is_relative_to(ROOT) or not reference_path.is_file() or hashlib.sha256(reference_path.read_bytes()).hexdigest()!=reference['sha256']:
                raise RuntimeError('The reference snapshot is unavailable')
        def submitted(remote_id):
            with Session() as db:
                current=db.get(PaidSceneCandidateAttempt,token)
                if not current or current.remote_id:raise RuntimeError('Candidate submission state changed')
                current.remote_id=remote_id;current.status='submitted';db.commit()
        with provider_slot('image'):
            provider=image_provider(settings)
            if settings.provider=='runpod':provider.generate(binding['prompt'],temporary,lambda:None,on_submitted=submitted,reference=reference_path)
            else:provider.generate(binding['prompt'],temporary,lambda:None)
        return save_paid_scene_candidate_output(token,temporary)
    except Exception as exc:
        logging.warning('Paid scene candidate failed: %s',type(exc).__name__)
        with Session() as db:
            current=db.get(PaidSceneCandidateAttempt,token)
            if current and current.status in ('intent','submitted') and current.recovery_owner==token:
                current.status='uncertain';current.recovery_owner=None;current.recovery_until=None;db.commit()
        raise HTTPException(502,'Candidate request may be billable. Check its recovery record and provider history; it will not be resubmitted automatically.') from exc
    finally:
        if folder_owned:(folder/'candidate.tmp.png').unlink(missing_ok=True)

@app.post('/api/paid-scene-candidates/{token}/resume')
def resume_paid_scene_candidate(token:UUID):
    """Retrieve a known RunPod job only; never dispatch a new submission."""
    from ..providers.image import image_provider, ImageSettings
    key=str(token);owner=str(uuid4());now=datetime.now(timezone.utc).replace(tzinfo=None)
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'));attempt=db.get(PaidSceneCandidateAttempt,key)
        if not attempt:raise HTTPException(404,'Paid candidate not found')
        if attempt.status=='completed':return public_scene_candidate(attempt)
        if attempt.provider!='runpod' or not attempt.remote_id:raise HTTPException(409,'No recoverable RunPod job ID is available; check provider history before starting another request')
        if attempt.status not in ('submitted','uncertain','recovering'):raise HTTPException(409,'This candidate is not available for retrieval')
        if attempt.recovery_until and attempt.recovery_until>now:raise HTTPException(409,'Candidate retrieval is already running')
        if not paid_generation_enabled() or not os.environ.get('RUNPOD_API_KEY'):raise HTTPException(403,'Enable the configured RunPod provider before retrieving this existing job')
        binding=json.loads(attempt.request_json);remote_id=attempt.remote_id
        attempt.status='recovering';attempt.recovery_owner=owner;attempt.recovery_until=now+timedelta(minutes=15);attempt.reviewed_at=None;db.commit()
    folder=ROOT/'scene-candidates'/key;temporary=None
    try:
        if folder.is_symlink() or not folder.is_dir():raise RuntimeError('Candidate storage is unavailable')
        with tempfile.NamedTemporaryFile(dir=folder,prefix='recover-',suffix='.png',delete=False) as output:temporary=Path(output.name)
        settings=ImageSettings.model_validate(binding['settings'])
        with provider_slot('image'):
            image_provider(settings).generate(binding['prompt'],temporary,lambda:None,remote_id=remote_id)
        return save_paid_scene_candidate_output(key,temporary,owner)
    except Exception as exc:
        logging.warning('Paid candidate retrieval failed: %s',type(exc).__name__)
        with Session() as db:
            current=db.get(PaidSceneCandidateAttempt,key)
            if current and current.recovery_owner==owner and current.status=='recovering':
                current.status='uncertain';current.recovery_owner=None;current.recovery_until=None;db.commit()
        raise HTTPException(502,'Could not retrieve the existing RunPod job. Its status and charges may remain uncertain; no new submission was made.') from exc
    finally:
        if temporary:temporary.unlink(missing_ok=True)

class LocalSceneCandidateRequest(BaseModel):
    scene_id: UUID
    expected_revision: int = Field(ge=0)


def scene_candidate_record(token: UUID):
    folder=ROOT/'scene-candidates'/str(token);record=folder/'record.json'
    if folder.is_symlink() or record.is_symlink() or not record.is_file():raise HTTPException(404,'Scene candidate not found')
    try:
        data=json.loads(record.read_text(encoding='utf-8'))
        if data.get('token')!=str(token):raise ValueError('Invalid record')
        return data
    except (OSError,ValueError,TypeError) as exc:raise HTTPException(500,'Scene candidate status is unavailable') from exc

@app.get('/api/scene-candidates/{token}')
def get_scene_candidate(token: UUID):
    return scene_candidate_record(token)

@app.post('/api/chapters/{chapter_id}/scene-candidates', status_code=201)
def generate_local_scene_candidate(chapter_id:int,data:LocalSceneCandidateRequest,idempotency_key:UUID=Header(alias='Idempotency-Key')):
    """Generate one local illustration without rendering or paid submissions."""
    from PIL import Image
    from ..providers.image import image_provider
    with Session() as db:
        chapter=require(db,Chapter,chapter_id)
        if chapter.plan_revision!=data.expected_revision:raise HTTPException(409,'The plan changed; save and reload before generating a candidate')
        if not chapter.plan:raise HTTPException(400,'Save a production plan first')
        plan=Plan.model_validate_json(chapter.plan);scene=next((item for item in plan.scenes if item.timeline_id==data.scene_id),None)
        if not scene:raise HTTPException(404,'Scene not found in the saved plan')
        prefs=provider_selections(db)
        try:settings=configured_image_settings(prefs['image'],prefs['local_config'])
        except ValueError as exc:raise HTTPException(400,'Check image provider configuration') from exc
        if settings.provider not in ('mock','comfyui'):
            raise HTTPException(403,'Standalone candidates support mock and local ComfyUI only. Paid image providers require the existing approved episode workflow.')
        if settings.provider=='mock' and scene.reference_item_id is not None:
            raise HTTPException(400,'Mock artwork cannot condition on a character reference')
        references=snapshot_references(db,chapter,plan.model_copy(update={'scenes':[scene]}),settings,{0}) if scene.reference_item_id is not None else {}
        reference=references.get(str(scene.timeline_id));novel_id=chapter.novel_id
        prompt=scene.visual_prompt
    root=ROOT/'scene-candidates';root.mkdir(parents=True,exist_ok=True)
    if root.is_symlink():raise HTTPException(500,'Candidate storage is unavailable')
    folder=root/str(idempotency_key)
    try:folder.mkdir()
    except FileExistsError as exc:raise HTTPException(409,'This candidate may already have started. Check its status before trying again.') from exc
    record={'token':str(idempotency_key),'chapter_id':chapter_id,'scene_id':str(data.scene_id),'plan_revision':data.expected_revision,
            'provider':settings.provider,'status':'running','asset_id':None,'note':'Mock artwork is a placeholder.' if settings.provider=='mock' else 'Local ComfyUI output is unverified until reviewed.'}
    record_path=folder/'record.json';record_path.write_text(json.dumps(record),encoding='utf-8')
    generated=folder/'candidate.tmp.png'
    try:
        settings=settings.model_copy(update={'seed_variant':idempotency_key.int % 1000000000 + 1})
        with provider_slot('comfyui' if settings.provider=='comfyui' else 'image'):
            if reference:
                reference_path=(ROOT/reference['path']).resolve()
                if not reference_path.is_relative_to(ROOT) or not reference_path.is_file() or hashlib.sha256(reference_path.read_bytes()).hexdigest()!=reference['sha256']:
                    raise RuntimeError('The reference snapshot is unavailable')
                image_provider(settings).generate(prompt,generated,lambda:None,reference=reference_path)
            else:image_provider(settings).generate(prompt,generated,lambda:None)
        raw=generated.read_bytes()
        if not raw or len(raw)>20*1024*1024:raise ValueError('Invalid candidate size')
        with Image.open(io.BytesIO(raw)) as source:
            if source.format!='PNG' or source.width*source.height>16777216:raise ValueError('Invalid candidate image')
            source.load();normalized=io.BytesIO();source.convert('RGB').save(normalized,format='PNG');content=normalized.getvalue()
        dest_dir=ROOT/'novels'/str(novel_id)/'illustrations';dest_dir.mkdir(parents=True,exist_ok=True)
        if dest_dir.is_symlink():raise RuntimeError('Illustration storage is unavailable')
        target=dest_dir/(hashlib.sha256(content).hexdigest()+'.png')
        if target.is_symlink():raise RuntimeError('Illustration storage is unavailable')
        with tempfile.NamedTemporaryFile(dir=dest_dir,suffix='.tmp',delete=False) as tmp:
            temporary=Path(tmp.name);tmp.write(content)
        try:temporary.replace(target)
        finally:temporary.unlink(missing_ok=True)
        with Session() as db:
            asset=ImageAsset(novel_id=novel_id,name=f'Scene candidate {str(data.scene_id)[:8]}',path=str(target.relative_to(ROOT)))
            db.add(asset);db.commit();record['asset_id']=asset.id
        record['status']='completed';record_path.write_text(json.dumps(record),encoding='utf-8');return record
    except Exception as exc:
        logging.warning('Local scene candidate failed: %s',type(exc).__name__)
        record['status']='failed';record['note']='The local request failed or its outcome is uncertain. Check the image library and local service before starting another.'
        record_path.write_text(json.dumps(record),encoding='utf-8')
        raise HTTPException(502,record['note']) from exc
    finally:generated.unlink(missing_ok=True)

@app.get('/api/images/{image_id}/file')
def image_file(image_id: int):
    with Session() as db:
        image = require(db, ImageAsset, image_id)
        path = (ROOT / image.path).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file(): raise HTTPException(404, 'Illustration file not found')
        return FileResponse(path, media_type='image/png', filename=path.name, content_disposition_type='inline')

@app.get('/api/novels/{novel_id}/chapters')
def chapters(novel_id: int, q: str = Query(default='', max_length=200)):
    with Session() as db:
        require(db, Novel, novel_id)
        query = select(Chapter).where(Chapter.novel_id == novel_id)
        if q:
            query = query.where(or_(Chapter.title.contains(q, autoescape=True), Chapter.text.contains(q, autoescape=True)))
        return [{**obj(x), 'plan': normalized_plan_json(x.plan)} for x in db.scalars(query.order_by(Chapter.number))]
@app.post('/api/novels/{novel_id}/chapters', status_code=201)
def create_chapter(novel_id: int, data: ChapterCreate, idempotency_key: UUID | None = Header(default=None, alias='Idempotency-Key')):
    with Session() as db:
        scope=f'chapter:{novel_id}';payload=data.model_dump()
        receipt=begin_creation(db,idempotency_key,scope,payload)
        if receipt: return obj(receipt_resources(db,receipt)[0])
        require(db, Novel, novel_id)
        if db.scalar(select(Chapter).where(Chapter.novel_id == novel_id, Chapter.number == data.number)): raise HTTPException(409, 'Episode number already exists')
        x = Chapter(novel_id=novel_id, creation_marker=str(idempotency_key) if idempotency_key else None, **payload); db.add(x)
        try:
            db.flush(); save_receipt(db,idempotency_key,scope,payload,[x.id]); db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'Episode number already exists') from exc
        return obj(x)
@app.post('/api/novels/{novel_id}/epub-preview')
async def preview_epub(novel_id: int, file: UploadFile = File(...)):
    with Session() as db: require(db, Novel, novel_id)
    sections=await read_epub_preview(file)
    return {'sections':sections, 'note':'Reading-order sections are candidates, not guaranteed chapter boundaries. Review before import.'}

@app.post('/api/novels/{novel_id}/pdf-preview')
async def preview_pdf(novel_id: int, file: UploadFile = File(...)):
    with Session() as db: require(db, Novel, novel_id)
    preview = await read_pdf_preview(file)
    return {**preview, 'note': 'Pages may be grouped after detected headings. Candidates are not guaranteed chapter boundaries; review them before import.'}

@app.post('/api/novels/{novel_id}/text-preview')
async def preview_text(novel_id: int, file: UploadFile = File(...)):
    with Session() as db: require(db, Novel, novel_id)
    sections = await read_text_preview(file)
    return {'sections': sections, 'note': 'Detected headings are candidates, not guaranteed chapter boundaries. Review before import.'}

@app.post('/api/novels/{novel_id}/chapters/batch', status_code=201)
def create_chapter_batch(novel_id: int, data: ChapterBatchCreate, idempotency_key: UUID | None = Header(default=None, alias='Idempotency-Key')):
    with Session() as db:
        scope=f'chapter-batch:{novel_id}';payload=[chapter.model_dump() for chapter in data.chapters]
        receipt=begin_creation(db,idempotency_key,scope,payload)
        if receipt:return [obj(record) for record in receipt_resources(db,receipt)]
        require(db, Novel, novel_id)
        records=[Chapter(novel_id=novel_id,creation_marker=str(idempotency_key) if idempotency_key else None,**chapter.model_dump()) for chapter in data.chapters]
        db.add_all(records)
        try:
            db.flush();save_receipt(db,idempotency_key,scope,payload,[record.id for record in records]);db.commit()
        except IntegrityError as exc:
            db.rollback();raise HTTPException(409,'An episode number is already in use; no chapters were imported') from exc
        return [obj(record) for record in records]

@app.post('/api/novels/{novel_id}/import', status_code=201)
async def import_file(novel_id: int, file: UploadFile = File(...), number: int = Query(default=1, ge=1, le=MAX_CHAPTER_NUMBER), idempotency_key: UUID | None = Header(default=None, alias='Idempotency-Key')):
    return create_chapter(novel_id, await read_chapter(file, number), idempotency_key)

@app.post('/api/novels/{novel_id}/import-many', status_code=201)
async def import_files(novel_id: int, files: list[UploadFile] = File(...), number: int = Query(default=1, ge=1, le=MAX_CHAPTER_NUMBER), idempotency_key: UUID | None = Header(default=None, alias='Idempotency-Key')):
    if not 1 <= len(files) <= 20: raise HTTPException(400, 'Import between 1 and 20 files at a time')
    if number + len(files) - 1 > MAX_CHAPTER_NUMBER: raise HTTPException(400, 'Batch episode numbers exceed the supported limit')
    with Session() as db: require(db, Novel, novel_id)
    parsed = [await read_chapter(file, number + index) for index, file in enumerate(files)]
    with Session() as db:
        scope=f'chapter-batch:{novel_id}'; payload=[chapter.model_dump() for chapter in parsed]
        receipt=begin_creation(db,idempotency_key,scope,payload)
        if receipt: return [obj(record) for record in receipt_resources(db,receipt)]
        require(db, Novel, novel_id)
        records = [Chapter(novel_id=novel_id, creation_marker=str(idempotency_key) if idempotency_key else None, **chapter.model_dump()) for chapter in parsed]
        db.add_all(records)
        try:
            db.flush(); save_receipt(db,idempotency_key,scope,payload,[record.id for record in records]); db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'An episode number is already in use; no files were imported') from exc
        return [obj(record) for record in records]

@app.get('/api/novels/{novel_id}/story-entities')
def list_story_entities(novel_id: int, chapter: int | None = Query(default=None, ge=1, le=MAX_CHAPTER_NUMBER), q: str = Query(default='', max_length=200)):
    with Session() as db:
        require(db, Novel, novel_id)
        query = select(StoryEntity).where(StoryEntity.novel_id == novel_id)
        if chapter is not None: query = query.where(StoryEntity.known_from <= chapter)
        entities = list(db.scalars(query.order_by(StoryEntity.name, StoryEntity.id)))
        needle = normalize_name(q)
        return [obj(entity) for entity in entities if not needle or needle in entity.normalized_name][:100]

@app.post('/api/novels/{novel_id}/story-entities', status_code=201)
def create_story_entity(novel_id: int, data: StoryEntityCreate):
    with Session() as db:
        require(db, Novel, novel_id)
        name = data.name
        if data.character_id is not None:
            character = require(db, Character, data.character_id)
            if character.novel_id != novel_id: raise HTTPException(404, 'Character not found in this novel')
            name = character.name
        entity = StoryEntity(novel_id=novel_id, category=data.category, name=name,
                             normalized_name=normalize_name(name), known_from=data.known_from, character_id=data.character_id)
        db.add(entity)
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'This character already has a linked story entity in this novel') from exc
        return obj(entity)

@app.get('/api/story-facts/{fact_id}/entities')
def fact_entities(fact_id: int):
    with Session() as db:
        require(db, StoryFact, fact_id)
        rows=db.execute(select(StoryEntity,StoryFactEntity.id).join(StoryFactEntity,StoryFactEntity.entity_id==StoryEntity.id).where(StoryFactEntity.fact_id==fact_id).order_by(StoryEntity.name))
        return [{**obj(entity),'link_id':link_id} for entity,link_id in rows]

@app.post('/api/story-facts/{fact_id}/entities', status_code=201)
def link_fact_entity(fact_id: int, data: StoryEntityLinkWrite):
    with Session() as db:
        # Keep the chapter-validity check atomic with fact edits and deletion.
        db.execute(text('BEGIN IMMEDIATE'))
        fact = require(db, StoryFact, fact_id)
        entity = require(db, StoryEntity, data.entity_id)
        if entity.novel_id != fact.novel_id: raise HTTPException(404, 'Entity not found in this novel')
        if entity.known_from > fact.start_chapter: raise HTTPException(400, 'Entity is not known when this fact starts')
        link = StoryFactEntity(fact_id=fact.id, entity_id=entity.id); db.add(link)
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'This entity is already linked') from exc
        return {**obj(entity),'link_id':link.id}

@app.delete('/api/story-facts/{fact_id}/entities/{entity_id}', status_code=204)
def unlink_fact_entity(fact_id: int, entity_id: int, expected_link_id: int | None = Query(default=None, gt=0, le=9223372036854775807)):
    from fastapi import Response
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        require(db, StoryFact, fact_id)
        link = db.scalar(select(StoryFactEntity).where(StoryFactEntity.fact_id == fact_id, StoryFactEntity.entity_id == entity_id))
        if not link: raise HTTPException(404, 'Entity link not found')
        if expected_link_id is not None and expected_link_id != link.id:
            raise HTTPException(409, 'Entity link changed; refresh it before unlinking')
        db.delete(link); db.commit()
    return Response(status_code=204)

@app.get('/api/story-facts/{fact_id}/evidence')
def fact_evidence(fact_id: int):
    with Session() as db:
        require(db, StoryFact, fact_id)
        proposals = db.scalars(select(ContinuityProposal).where(ContinuityProposal.accepted_fact_id == fact_id))
        return [{'chapter_id': proposal.chapter_id, 'proposal_id':proposal.id, 'source':json.loads(proposal.data_json)} for proposal in proposals]

@app.get('/api/novels/{novel_id}/story-facts')
def story_facts(novel_id: int):
    with Session() as db:
        require(db, Novel, novel_id)
        return [obj(fact) for fact in db.scalars(select(StoryFact).where(StoryFact.novel_id == novel_id).order_by(StoryFact.start_chapter.desc(), StoryFact.id.desc()))]

@app.get('/api/novels/{novel_id}/story-fact-overlaps')
def story_fact_overlaps(novel_id: int):
    with Session() as db:
        # Keep the facts and their link signatures in the same SQLite snapshot.
        db.execute(text('BEGIN'))
        require(db, Novel, novel_id)
        return possible_overlaps(db, novel_id)

@app.get('/api/novels/{novel_id}/story-fact-decisions')
def story_fact_decisions(novel_id: int):
    with Session() as db:
        db.execute(text('BEGIN'))
        require(db, Novel, novel_id)
        decisions = list(db.scalars(select(OverlapDecision).where(OverlapDecision.novel_id == novel_id, OverlapDecision.decision != 'reopened')))
        result = []
        for decision in decisions:
            first, second = db.get(StoryFact, decision.first_id), db.get(StoryFact, decision.second_id)
            if first and second:
                result.append({**obj(decision), 'current':decision.signature == pair_signature(first, second, db),
                               'first':obj(first), 'second':obj(second)})
        return result

@app.post('/api/novels/{novel_id}/story-fact-decisions')
def decide_story_fact_overlap(novel_id: int, data: OverlapDecisionWrite):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        require(db, Novel, novel_id)
        first_id, second_id = sorted([data.first_id, data.second_id])
        first, second = require(db, StoryFact, first_id), require(db, StoryFact, second_id)
        if first.novel_id != novel_id or second.novel_id != novel_id:
            raise HTTPException(404, 'Facts not found in this novel')
        first_entities = set(db.scalars(select(StoryFactEntity.entity_id).where(StoryFactEntity.fact_id == first.id)))
        second_entities = set(db.scalars(select(StoryFactEntity.entity_id).where(StoryFactEntity.fact_id == second.id)))
        same_subject = first.normalized_subject == second.normalized_subject
        if (first.category != second.category or not (same_subject or first_entities.intersection(second_entities))
            or first.normalized_content == second.normalized_content
            or (first.end_chapter is not None and first.end_chapter < second.start_chapter)
            or (second.end_chapter is not None and second.end_chapter < first.start_chapter)):
            raise HTTPException(400, 'These facts are not an overlapping pair')
        signature = pair_signature(first, second, db)
        if data.expected_signature is not None and data.expected_signature != signature:
            raise HTTPException(409, 'These facts or their links changed; refresh before reviewing')
        decision = db.scalar(select(OverlapDecision).where(OverlapDecision.first_id == first_id, OverlapDecision.second_id == second_id))
        review_version = f'{decision.id}:{decision.revision}' if decision else 'none'
        if data.expected_review_version is not None and data.expected_review_version != review_version:
            raise HTTPException(409, 'This pair was reviewed elsewhere; refresh before reviewing')
        if not decision:
            decision = OverlapDecision(novel_id=novel_id, first_id=first_id, second_id=second_id)
            db.add(decision)
        else:
            decision.revision += 1
        decision.signature = signature; decision.decision = data.decision
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'This pair was already reviewed; refresh and retry') from exc
        return obj(decision)

@app.delete('/api/novels/{novel_id}/story-fact-decisions/{decision_id}', status_code=204)
def reopen_story_fact_overlap(novel_id: int, decision_id: int, expected_signature: str | None = None, expected_decision: str | None = None, expected_revision: int | None = None):
    from fastapi import Response
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        require(db, Novel, novel_id)
        decision = require(db, OverlapDecision, decision_id)
        if decision.novel_id != novel_id: raise HTTPException(404, 'Decision not found in this novel')
        if decision.decision == 'reopened': raise HTTPException(404, 'Review is already reopened')
        if ((expected_signature is not None and expected_signature != decision.signature)
                or (expected_decision is not None and expected_decision != decision.decision)
                or (expected_revision is not None and expected_revision != decision.revision)):
            raise HTTPException(409, 'This review changed; refresh before reopening it')
        # Preserve the review identity and monotonic version across reopen cycles.
        decision.decision = 'reopened'
        decision.revision += 1
        db.commit()
    return Response(status_code=204)

@app.post('/api/novels/{novel_id}/story-facts', status_code=201)
def create_story_fact(novel_id: int, data: StoryFactWrite):
    with Session() as db:
        require(db, Novel, novel_id)
        fact = StoryFact(novel_id=novel_id, **data.model_dump()); db.add(fact); db.commit(); return obj(fact)

@app.put('/api/story-facts/{fact_id}')
def update_story_fact(fact_id: int, data: StoryFactUpdate):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        fact = require(db, StoryFact, fact_id)
        if data.expected_revision is not None and data.expected_revision != fact.revision:
            raise HTTPException(409, 'Story fact changed; reload it before saving')
        source_chapters = db.scalars(select(Chapter.number).join(ContinuityProposal, ContinuityProposal.chapter_id == Chapter.id).where(ContinuityProposal.accepted_fact_id == fact_id))
        if any(data.start_chapter < number for number in source_chapters):
            raise HTTPException(400, 'A fact cannot start before its source chapter')
        linked = db.scalars(select(StoryEntity).join(StoryFactEntity, StoryFactEntity.entity_id == StoryEntity.id).where(StoryFactEntity.fact_id == fact_id))
        if any(data.start_chapter < entity.known_from for entity in linked):
            raise HTTPException(400, 'A linked entity is not known when this fact starts')
        for key, value in data.model_dump(exclude={'expected_revision'}).items(): setattr(fact, key, value)
        fact.revision += 1
        db.commit(); return obj(fact)

@app.delete('/api/story-facts/{fact_id}', status_code=204)
def delete_story_fact(fact_id: int, expected_revision: int | None = Query(default=None, ge=0)):
    from fastapi import Response
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        fact = require(db, StoryFact, fact_id)
        if expected_revision is not None and expected_revision != fact.revision:
            raise HTTPException(409, 'Story fact changed; reload it before deleting')
        db.execute(delete(StoryFactEntity).where(StoryFactEntity.fact_id == fact_id))
        db.execute(delete(OverlapDecision).where(or_(OverlapDecision.first_id == fact_id, OverlapDecision.second_id == fact_id)))
        db.execute(update(ContinuityProposal).where(ContinuityProposal.accepted_fact_id == fact_id).values(accepted_fact_id=None,revision=ContinuityProposal.revision+1))
        db.delete(fact); db.commit()
    return Response(status_code=204)

def proposal_object(proposal):
    return {'id':proposal.id, 'chapter_id':proposal.chapter_id, 'status':proposal.status,
            'revision':proposal.revision, 'accepted_fact_id':proposal.accepted_fact_id, 'data':json.loads(proposal.data_json)}

def save_director_proposals(db, chapter, candidates):
    """Save exact-source Director suggestions for human review, never as facts."""
    from ..agents.continuity.extraction import ProposedFact, Proposals
    if not candidates:return
    db.refresh(chapter)
    for candidate in candidates[:25]:
        try:
            fact=ProposedFact(**candidate,start_chapter=chapter.number)
            validate_sources(Proposals(facts=[fact]),chapter)
        except (TypeError,ValueError):
            continue
        data=fact.model_dump_json();fingerprint=hashlib.sha256(data.encode()).hexdigest()
        db.execute(sqlite_insert(ContinuityProposal).values(chapter_id=chapter.id,fingerprint=fingerprint,
            data_json=data,status='pending',revision=0,created_at=datetime.now(timezone.utc).replace(tzinfo=None))
            .on_conflict_do_nothing(index_elements=['chapter_id','fingerprint']))

@app.get('/api/chapters/{chapter_id}/continuity-proposals')
def list_continuity_proposals(chapter_id: int):
    with Session() as db:
        require(db, Chapter, chapter_id)
        return [proposal_object(p) for p in db.scalars(select(ContinuityProposal).where(ContinuityProposal.chapter_id == chapter_id).order_by(ContinuityProposal.id))]

@app.post('/api/chapters/{chapter_id}/continuity-proposals')
def extract_continuity_proposals(chapter_id: int):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        try:
            with provider_slot('director'):
                proposals = configured_extractor(provider_selections(db)['local_config']).extract(chapter, context_for_chapter(db, chapter))
            validate_sources(proposals, chapter)
        except Exception as exc:
            logging.warning('Continuity extraction failed: %s', type(exc).__name__)
            raise HTTPException(502, 'Continuity extraction failed; check the provider and review the chapter.') from exc
        existing = {p.fingerprint for p in db.scalars(select(ContinuityProposal).where(ContinuityProposal.chapter_id == chapter_id))}
        for fact in proposals.facts:
            data = fact.model_dump_json()
            fingerprint = hashlib.sha256(data.encode()).hexdigest()
            if fingerprint not in existing:
                db.add(ContinuityProposal(chapter_id=chapter_id, fingerprint=fingerprint, data_json=data))
                existing.add(fingerprint)
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'Another extraction saved proposals; refresh and retry') from exc
        return [proposal_object(p) for p in db.scalars(select(ContinuityProposal).where(ContinuityProposal.chapter_id == chapter_id).order_by(ContinuityProposal.id))]

@app.get('/api/continuity-proposals/{proposal_id}/entity-suggestions')
def proposal_entity_suggestions(proposal_id: int, subject: str = Query(min_length=1, max_length=200), chapter: int | None = Query(default=None, ge=1, le=MAX_CHAPTER_NUMBER)):
    with Session() as db:
        proposal = require(db, ContinuityProposal, proposal_id)
        source = require(db, Chapter, proposal.chapter_id)
        effective = chapter if chapter is not None else source.number
        if effective < source.number: raise HTTPException(400, 'A fact cannot start before its source chapter')
        return suggest_story_entities(db, source.novel_id, subject, effective)

@app.post('/api/continuity-proposals/{proposal_id}/accept')
def accept_continuity_proposal(proposal_id: int, data: ProposalAccept):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        proposal = require(db, ContinuityProposal, proposal_id)
        if data.expected_revision is not None and data.expected_revision != proposal.revision:
            raise HTTPException(409, 'Proposal changed; reload it before reviewing')
        chapter = require(db, Chapter, proposal.chapter_id)
        if data.start_chapter < chapter.number: raise HTTPException(400, 'A fact cannot start before its source chapter')
        if proposal.status == 'accepted':
            fact = db.get(StoryFact, proposal.accepted_fact_id) if proposal.accepted_fact_id else None
            if fact: return obj(fact)
            raise HTTPException(409, 'This proposal was already accepted; its fact no longer exists')
        if data.entity_id is not None:
            entity = require(db, StoryEntity, data.entity_id)
            if entity.novel_id != chapter.novel_id: raise HTTPException(404, 'Entity not found in this novel')
            if entity.known_from > data.start_chapter: raise HTTPException(400, 'Entity is not known when this fact starts')
        claimed = db.execute(update(ContinuityProposal).where(ContinuityProposal.id == proposal_id, ContinuityProposal.status == 'pending').values(status='accepting',revision=ContinuityProposal.revision+1))
        if not claimed.rowcount: raise HTTPException(409, 'Proposal has already been reviewed')
        fact = StoryFact(novel_id=chapter.novel_id, **data.model_dump(exclude={'entity_id','expected_revision'})); db.add(fact); db.flush()
        if data.entity_id is not None: db.add(StoryFactEntity(fact_id=fact.id, entity_id=data.entity_id))
        proposal.status = 'accepted'; proposal.accepted_fact_id = fact.id; db.commit()
        return obj(fact)

@app.post('/api/continuity-proposals/{proposal_id}/reject')
def reject_continuity_proposal(proposal_id: int, expected_revision: int | None = Query(default=None, ge=0, le=9223372036854775807)):
    with Session() as db:
        require(db, ContinuityProposal, proposal_id)
        conditions=[ContinuityProposal.id == proposal_id, ContinuityProposal.status == 'pending']
        if expected_revision is not None: conditions.append(ContinuityProposal.revision == expected_revision)
        result = db.execute(update(ContinuityProposal).where(*conditions).values(status='rejected',revision=ContinuityProposal.revision+1))
        if not result.rowcount: raise HTTPException(409, 'Proposal has already been reviewed')
        db.commit(); return {'status':'rejected'}

@app.post('/api/continuity-proposals/{proposal_id}/reopen')
def reopen_continuity_proposal(proposal_id: int, expected_revision: int | None = Query(default=None, ge=0, le=9223372036854775807)):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        require(db, ContinuityProposal, proposal_id)
        conditions=[ContinuityProposal.id==proposal_id,ContinuityProposal.status.in_(['rejected','accepted']),ContinuityProposal.accepted_fact_id.is_(None)]
        if expected_revision is not None: conditions.append(ContinuityProposal.revision==expected_revision)
        changed=db.execute(update(ContinuityProposal).where(*conditions).values(status='pending',revision=ContinuityProposal.revision+1))
        if not changed.rowcount:
            raise HTTPException(409, 'Only rejected proposals or proposals whose accepted fact was removed can be reopened')
        db.commit()
        proposal=db.get(ContinuityProposal,proposal_id);db.refresh(proposal)
        return proposal_object(proposal)

@app.get('/api/chapters/{chapter_id}/story-context')
def story_context(chapter_id: int):
    with Session() as db: return context_for_chapter(db, require(db, Chapter, chapter_id))

def create_character_with_voice(db, novel_id, name, characters, default_voice, openai_settings):
    used = {c.voice_id for c in characters} | {'en-us'}
    voice = next((v for v in VOICES if v not in used), [v for v in VOICES if v != 'en-us'][len(characters) % (len(VOICES) - 1)])
    if openai_settings:
        mapping = openai_settings.openai_realtime_voice_map
        assigned = {resolve_openai_voice_id('en-us', mapping)}
        assigned.update(resolve_openai_voice_id(c.voice_id, mapping) for c in characters
                        if (c.voice_provider or default_voice) == 'openai_realtime')
        slot = next((v for v in VOICES if v != 'en-us' and v not in used
                     and resolve_openai_voice_id(v, mapping) not in assigned), None)
        direct = next((v for v in sorted(OPENAI_BUILTIN_VOICES) if v not in assigned), None)
        if slot: voice = slot
        elif direct: voice = OPENAI_VOICE_PREFIX + direct
    character = Character(novel_id=novel_id, name=name, voice_id=voice, description='')
    db.add(character); db.flush()
    return character


def resolve_plan_characters(db, novel_id: int, plan: Plan, chapter_number: int):
    characters = list(db.scalars(select(Character).where(Character.novel_id == novel_id)))
    by_id = {c.id: c for c in characters}
    index = name_index(db, novel_id, chapter_number)
    all_names = name_index(db, novel_id)
    # Use the complete built-in OpenAI voice set when that is the current
    # default. Shared slots stay preferred for portability; direct IDs extend
    # the cast without silently changing previously assigned voices.
    preferences = provider_selections(db)
    default_voice = (preferences['voice'] or os.environ.get('VOICE_PROVIDER', 'system')).lower()
    openai_settings = None
    if default_voice == 'openai_realtime':
        try: openai_settings = configured_voice_settings(default_voice, preferences['local_config'])
        except ValueError: pass  # Analysis must remain possible before paid settings are complete.
    def resolve(name):
        name = name.strip()
        if not name: return name
        if len(name) > 200:
            raise HTTPException(422, 'Character names in a scene cannot exceed 200 characters')
        normalized = normalize_name(name)
        if normalized == normalize_name('Narrator'): return 'Narrator'
        matches = index.get(normalized, set())
        if len(matches) > 1: raise HTTPException(409, f'Ambiguous character name: {name}; resolve aliases first')
        if matches: return by_id[next(iter(matches))].name
        if normalized in all_names: raise HTTPException(409, 'This name is an alias with no applicable chapter; review its known-from chapter before using it')
        character = create_character_with_voice(db, novel_id, name, characters, default_voice, openai_settings)
        characters.append(character); by_id[character.id] = character; index[normalized] = {character.id}
        return character.name
    for scene in plan.scenes:
        scene.characters = list(dict.fromkeys(resolved for name in scene.characters if name.strip()
                                              if (resolved := resolve(name)) != 'Narrator'))
        for segment in scene.segments: segment.speaker = resolve(segment.speaker)

def require_manageable_plan(plan):
    if sum(len(scene.segments) for scene in plan.scenes) > MAX_OFFLINE_SEGMENTS:
        raise HTTPException(422, 'Plan has too many speech and narration segments; split the chapter before production.')


def persist_plan_revision(db, chapter, plan, expected_revision):
    require_manageable_plan(plan)
    if any(scene.chapter_id != chapter.id for scene in plan.scenes):
        raise HTTPException(400, 'Scene chapter ID mismatch')
    # Serialize identity resolution with other plan saves and alias creation.
    # Director/provider work has already finished before this short write lock.
    db.execute(text('BEGIN IMMEDIATE'))
    resolve_plan_characters(db, chapter.novel_id, plan, chapter.number)
    serialized = plan.model_dump_json()
    result = db.execute(update(Chapter).where(Chapter.id == chapter.id, Chapter.plan_revision == expected_revision)
                        .values(plan=serialized, status='review', plan_revision=Chapter.plan_revision + 1))
    if not result.rowcount:
        db.rollback(); raise HTTPException(409, 'The plan changed since it was opened; reload before saving')
    version = expected_revision + 1
    db.add(PlanRevision(chapter_id=chapter.id, version=version, plan_json=serialized))
    try: db.commit()
    except IntegrityError as exc:
        db.rollback(); raise HTTPException(409, 'The plan changed since it was opened; reload before saving') from exc
    return version

@app.get('/api/chapters/{chapter_id}/timeline')
def chapter_timeline(chapter_id: int):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
        return project_plan(Plan.model_validate_json(chapter.plan), chapter.plan_revision)

@app.patch('/api/chapters/{chapter_id}/timeline')
def edit_chapter_timeline(chapter_id: int, data: TimelineWrite):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
        if chapter.plan_revision != data.expected_revision:
            raise HTTPException(409, 'The plan changed since it was opened; reload before saving')
        for edit in data.edits:
            if isinstance(edit, VisualEdit) and 'image_asset_id' in edit.model_fields_set and edit.image_asset_id is not None:
                asset = db.get(ImageAsset, edit.image_asset_id)
                if not asset or asset.novel_id != chapter.novel_id: raise HTTPException(400, 'Image asset is not available in this novel')
            if isinstance(edit, SoundEdit) and 'asset_id' in edit.model_fields_set and edit.asset_id is not None:
                asset = db.get(SoundAsset, edit.asset_id)
                if not asset or asset.novel_id != chapter.novel_id: raise HTTPException(400, 'Sound asset is not available in this novel')
        try: plan = apply_edits(Plan.model_validate_json(chapter.plan), data.edits)
        except ValueError as exc: raise HTTPException(422, str(exc)) from exc
        revision = persist_plan_revision(db, chapter, plan, data.expected_revision)
        return {'plan': plan, 'timeline': project_plan(plan, revision)}

@app.get('/api/chapters/{chapter_id}/timeline-v2')
def chapter_timeline_v2(chapter_id: int):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
        return document_from_plan(Plan.model_validate_json(chapter.plan), chapter.plan_revision)

@app.get('/api/chapters/{chapter_id}/timeline-v2/revisions/{revision}')
def historical_timeline_v2(chapter_id: int, revision: int):
    with Session() as db:
        require(db, Chapter, chapter_id)
        saved = db.scalar(select(PlanRevision).where(PlanRevision.chapter_id == chapter_id, PlanRevision.version == revision))
        if not saved: raise HTTPException(404, 'Timeline revision not found')
        return document_from_plan(Plan.model_validate_json(saved.plan_json), revision)

@app.put('/api/chapters/{chapter_id}/timeline-v2')
def save_timeline_v2(chapter_id: int, document: TimelineDocument):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
        if document.revision is None or document.revision != chapter.plan_revision:
            raise HTTPException(409, 'The timeline changed since it was opened; reload before saving')
        try: plan = apply_document(Plan.model_validate_json(chapter.plan), document)
        except ValueError as exc: raise HTTPException(422, str(exc)) from exc
        image_ids = {scene.image_asset_id for scene in plan.scenes if scene.image_asset_id is not None} | {scene.parallax_mask_asset_id for scene in plan.scenes if scene.parallax_mask_asset_id is not None}
        sound_ids = {cue.asset_id for scene in plan.scenes for cue in scene.sound_cues}
        images = set(db.scalars(select(ImageAsset.id).where(ImageAsset.novel_id == chapter.novel_id, ImageAsset.id.in_(image_ids)))) if image_ids else set()
        sounds = set(db.scalars(select(SoundAsset.id).where(SoundAsset.novel_id == chapter.novel_id, SoundAsset.id.in_(sound_ids)))) if sound_ids else set()
        if images != image_ids or sounds != sound_ids: raise HTTPException(400, 'A timeline asset is not available in this novel')
        reference_ids = {scene.reference_item_id for scene in plan.scenes if scene.reference_item_id is not None}
        if reference_ids:
            references = set(db.scalars(select(CharacterReferenceItem.id).join(Character, Character.id == CharacterReferenceItem.character_id)
                .where(Character.novel_id == chapter.novel_id, CharacterReferenceItem.id.in_(reference_ids))))
            if references != reference_ids: raise HTTPException(400, 'A timeline reference is not available in this novel')
        revision = persist_plan_revision(db, chapter, plan, document.revision)
        return {'plan':plan, 'timeline':document_from_plan(plan, revision)}

@app.get('/api/chapters/{chapter_id}/timeline-v3')
def chapter_timeline_v3(chapter_id: int):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
        return multitrack_from_plan(Plan.model_validate_json(chapter.plan), chapter.plan_revision)

@app.get('/api/chapters/{chapter_id}/timeline-v3/revisions/{revision}')
def historical_timeline_v3(chapter_id: int, revision: int):
    with Session() as db:
        require(db, Chapter, chapter_id)
        saved = db.scalar(select(PlanRevision).where(PlanRevision.chapter_id == chapter_id, PlanRevision.version == revision))
        if not saved: raise HTTPException(404, 'Timeline revision not found')
        return multitrack_from_plan(Plan.model_validate_json(saved.plan_json), revision)

@app.put('/api/chapters/{chapter_id}/timeline-v3')
def save_timeline_v3(chapter_id: int, document: MultiTrackDocument):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
        if document.revision is None or document.revision != chapter.plan_revision:
            raise HTTPException(409, 'The timeline changed since it was opened; reload before saving')
        try: plan = apply_multitrack(Plan.model_validate_json(chapter.plan), document)
        except ValueError as exc: raise HTTPException(422, str(exc)) from exc
        image_ids = {scene.image_asset_id for scene in plan.scenes if scene.image_asset_id is not None} | {scene.parallax_mask_asset_id for scene in plan.scenes if scene.parallax_mask_asset_id is not None} | {cut.image_asset_id for scene in plan.scenes for cut in scene.visual_cuts}
        sound_ids = {cue.asset_id for scene in plan.scenes for cue in [*scene.sound_cues, *scene.music_clips]}
        images = set(db.scalars(select(ImageAsset.id).where(ImageAsset.novel_id == chapter.novel_id, ImageAsset.id.in_(image_ids)))) if image_ids else set()
        sounds = set(db.scalars(select(SoundAsset.id).where(SoundAsset.novel_id == chapter.novel_id, SoundAsset.id.in_(sound_ids)))) if sound_ids else set()
        if images != image_ids or sounds != sound_ids: raise HTTPException(400, 'A timeline asset is not available in this novel')
        reference_ids = {scene.reference_item_id for scene in plan.scenes if scene.reference_item_id is not None}
        if reference_ids:
            references = set(db.scalars(select(CharacterReferenceItem.id).join(Character, Character.id == CharacterReferenceItem.character_id).where(Character.novel_id == chapter.novel_id, CharacterReferenceItem.id.in_(reference_ids))))
            if references != reference_ids: raise HTTPException(400, 'A timeline reference is not available in this novel')
        revision = persist_plan_revision(db, chapter, plan, document.revision)
        return {'plan':plan, 'timeline':multitrack_from_plan(plan, revision)}

@app.get('/api/jobs/{job_id}/timeline-v3')
def job_timeline_v3(job_id: int):
    with Session() as db:
        job = require(db, Job, job_id)
        if not job.plan_snapshot: raise HTTPException(400, 'This legacy job has no saved plan snapshot')
        return multitrack_from_plan(Plan.model_validate_json(job.plan_snapshot), job.plan_revision_snapshot)

@app.get('/api/jobs/{job_id}/timeline-v2')
def job_timeline_v2(job_id: int):
    with Session() as db:
        job = require(db, Job, job_id)
        if not job.plan_snapshot: raise HTTPException(400, 'This legacy job has no saved plan snapshot')
        return document_from_plan(Plan.model_validate_json(job.plan_snapshot), job.plan_revision_snapshot)

class CinematicDraftRequest(BaseModel):
    scene: dict

@app.post('/api/chapters/{chapter_id}/cinematic-direction-draft')
def cinematic_direction_draft(chapter_id: int, data: CinematicDraftRequest):
    """Return source-based suggestions only; never save or dispatch generation."""
    from ..schemas import Scene
    from ..services.cinematic_planning import apply_motion_beats, suggest_source_beats
    try:
        scene=Scene.model_validate(data.scene)
    except ValueError as exc:
        raise HTTPException(422,'The scene draft is invalid; review it before planning.') from exc
    with Session() as db:
        chapter=require(db,Chapter,chapter_id)
        if scene.chapter_id != chapter.id or not chapter.plan:
            raise HTTPException(400,'Save this scene in the current chapter first.')
        saved=Plan.model_validate_json(chapter.plan)
        if not any(item.timeline_id==scene.timeline_id for item in saved.scenes):
            raise HTTPException(400,'Save this scene in the current chapter first.')
    if scene.animation_takes or scene.animation_candidate_id:
        raise HTTPException(409,'Existing motion takes or an approved candidate are preserved.')
    apply_motion_beats(scene,suggest_source_beats(scene))
    return {'scene_id':str(scene.timeline_id),'animation_takes':[take.model_dump(mode='json') for take in scene.animation_takes],
            'note':'Local text-based suggestions; timing within spoken segments is approximate. Review before saving.'}

@app.get('/api/chapters/{chapter_id}/plan-revisions')
def list_plan_revisions(chapter_id: int):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        revisions = list(db.scalars(select(PlanRevision).where(PlanRevision.chapter_id == chapter_id).order_by(PlanRevision.version.desc())))
        return {'current_revision':chapter.plan_revision, 'plan':json.loads(normalized_plan_json(chapter.plan)) if chapter.plan else None,
                'revisions':[{'version':r.version, 'created_at':r.created_at, 'plan':json.loads(r.plan_json)} for r in revisions]}

@app.put('/api/chapters/{chapter_id}/plan-revisions')
def save_plan_revision(chapter_id: int, data: PlanRevisionWrite):
    # Validate new edits without making historical plan snapshots unreadable.
    for scene in data.plan.scenes:
        if scene.target_duration is not None:
            if any(item.offset >= scene.target_duration for item in scene.sound_cues):
                raise HTTPException(422, 'Sound cue starts outside the scene target duration')
            if any(item.start_offset is not None and item.start_offset >= scene.target_duration for item in scene.segments):
                raise HTTPException(422, 'Speech starts outside the scene target duration')
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        # Match the v3 timeline endpoint's ownership checks when saving from the studio.
        image_ids = {scene.image_asset_id for scene in data.plan.scenes if scene.image_asset_id is not None} | {scene.parallax_mask_asset_id for scene in data.plan.scenes if scene.parallax_mask_asset_id is not None} | {cut.image_asset_id for scene in data.plan.scenes for cut in scene.visual_cuts}
        sound_ids = {cue.asset_id for scene in data.plan.scenes for cue in [*scene.sound_cues, *scene.music_clips]}
        images = set(db.scalars(select(ImageAsset.id).where(ImageAsset.novel_id == chapter.novel_id, ImageAsset.id.in_(image_ids)))) if image_ids else set()
        sounds = set(db.scalars(select(SoundAsset.id).where(SoundAsset.novel_id == chapter.novel_id, SoundAsset.id.in_(sound_ids)))) if sound_ids else set()
        if images != image_ids or sounds != sound_ids: raise HTTPException(400, 'A timeline asset is not available in this novel')
        reference_ids = {scene.reference_item_id for scene in data.plan.scenes if scene.reference_item_id is not None}
        if reference_ids:
            references = set(db.scalars(select(CharacterReferenceItem.id).join(Character, Character.id == CharacterReferenceItem.character_id).where(Character.novel_id == chapter.novel_id, CharacterReferenceItem.id.in_(reference_ids))))
            if references != reference_ids: raise HTTPException(400, 'A timeline reference is not available in this novel')
        version = persist_plan_revision(db, chapter, data.plan, data.expected_revision)
        return {'current_revision':version, 'plan':data.plan}

class PaidDirectorCreate(BaseModel):
    estimate_token: str = Field(pattern=r'^[0-9a-f]{64}$')
    expected_revision: int = Field(ge=0)
    mode: Literal['preserve','abridged'] = 'preserve'
    max_cost: Decimal = Field(ge=0, le=1000000, max_digits=13, decimal_places=6)
    paid_confirmed: bool = False
    autopilot_context: bool = False

def paid_director_quote(db, chapter, mode, autopilot_context=False):
    novel=require(db,Novel,chapter.novel_id)
    context=context_for_chapter(db,chapter,include_autopilot_proposals=autopilot_context)
    # Supply only unambiguous, chapter-valid cast names actually mentioned in
    # this source. This also binds the approved quote to the cast snapshot.
    from ..agents.continuity.memory import mentions_subject
    cast_names={c.id:c.name for c in db.scalars(select(Character).where(Character.novel_id==chapter.novel_id))}
    for alias,ids in name_index(db,chapter.novel_id,chapter.number).items():
        if len(ids)==1 and mentions_subject(chapter.text,alias):
            canonical=cast_names.get(next(iter(ids)))
            if canonical:
                context.append({'category':'character','subject':alias,'content':'Existing cast member',
                                'known_cast_canonical':canonical})
    try:
        preferences=provider_selections(db)
        selected=(preferences['director'] or os.environ.get('DIRECTOR_PROVIDER','mock')).lower()
        director,pricing=(configured_openai_director() if selected=='openai' else configured_anthropic_director() if selected=='anthropic' else configured_runpod_director(preferences['local_config']))
        if mode == 'abridged':
            from ..providers.director import OfflineDirector
            abridge_plan(OfflineDirector().analyze(chapter.id,chapter.text,novel.style,context))
        quote,batches=estimate_runpod_director(chapter.id,chapter.text,novel.style,context,director,pricing)
    except ValueError as exc:
        raise HTTPException(400, 'Check the selected paid Director configuration, rates, chapter length and analysis mode.') from exc
    quote['estimate_token']=hashlib.sha256(f"{quote['estimate_token']}:{chapter.plan_revision}:{mode}".encode()).hexdigest()
    quote['plan_revision']=chapter.plan_revision
    quote['monthly_reserved_micros']=monthly_reserved(db)
    return quote,(director,batches,chapter.text,novel.style,context)

@app.get('/api/chapters/{chapter_id}/paid-analysis/estimate')
def paid_analysis_estimate(chapter_id: int, mode: Literal['preserve','abridged']='preserve'):
    with Session() as db:
        return paid_director_quote(db,require(db,Chapter,chapter_id),mode)[0]

def paid_director_result(attempt):
    return {'token':attempt.token,'chapter_id':attempt.chapter_id,'status':attempt.status,
            'estimate_micros':attempt.estimate_micros,'plan_revision':attempt.plan_revision}

@app.get('/api/chapters/{chapter_id}/paid-analysis')
def recent_paid_analyses(chapter_id: int):
    with Session() as db:
        require(db,Chapter,chapter_id)
        attempts=db.scalars(select(PaidDirectorAttempt).where(PaidDirectorAttempt.chapter_id==chapter_id,
            ~select(PaidCreativeProposal.token).where(PaidCreativeProposal.token==PaidDirectorAttempt.token).exists())
            .order_by(PaidDirectorAttempt.created_at.desc(),PaidDirectorAttempt.token.desc()).limit(20))
        return [paid_director_result(attempt) for attempt in attempts]

@app.get('/api/paid-analyses/{token}')
def paid_analysis_status(token: UUID):
    with Session() as db:
        attempt=db.get(PaidDirectorAttempt,str(token))
        if not attempt or db.get(PaidCreativeProposal, str(token)): raise HTTPException(404,'Analysis request not found')
        return paid_director_result(attempt)

@app.post('/api/chapters/{chapter_id}/paid-analysis')
def start_paid_analysis(chapter_id: int, data: PaidDirectorCreate, idempotency_key: UUID = Header(alias='Idempotency-Key')):
    token=str(idempotency_key)
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        existing=db.get(PaidDirectorAttempt,token)
        if existing:
            if existing.chapter_id!=chapter_id or existing.estimate_token!=data.estimate_token or db.get(PaidCreativeProposal,token):
                raise HTTPException(409,'This recovery key belongs to a different analysis')
            return paid_director_result(existing)
        active=db.scalar(select(PaidDirectorAttempt.token).where(PaidDirectorAttempt.chapter_id==chapter_id,
            PaidDirectorAttempt.status=='intent',PaidDirectorAttempt.reviewed_at.is_(None)).limit(1))
        if active: raise HTTPException(409,'Another analysis request for this chapter may still be running. Check its history and provider status before starting another.')
        if not paid_generation_enabled(): raise HTTPException(403,'Paid generation is disabled in backend configuration')
        if not data.paid_confirmed: raise HTTPException(400,'Confirm paid analysis after reviewing its estimate')
        chapter=require(db,Chapter,chapter_id)
        if chapter.plan_revision!=data.expected_revision: raise HTTPException(409,'The plan changed; review a new analysis estimate')
        quote,(director,batches,source,style,context)=paid_director_quote(db,chapter,data.mode,data.autopilot_context)
        if not os.environ.get(director.credential_env): raise HTTPException(400,'Configure the selected Director credential on the backend')
        if quote['estimate_token']!=data.estimate_token: raise HTTPException(409,'Analysis inputs changed; review a new estimate')
        if dollars_to_micros(data.max_cost)<quote['estimated_micros']: raise HTTPException(400,'Analysis limit is below the estimate')
        if quote['monthly_reserved_micros']+quote['estimated_micros']>quote['monthly_limit_micros']:
            raise HTTPException(400,'Monthly reservation limit is too low for this analysis')
        attempt=PaidDirectorAttempt(token=token,chapter_id=chapter_id,estimate_token=data.estimate_token,
            estimate_micros=quote['estimated_micros'],plan_revision=data.expected_revision,status='intent')
        db.add(attempt);db.commit()
    position=0
    def authorize(payload):
        nonlocal position
        digest=hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
        if position>=len(batches) or digest!=batches[position]: raise RuntimeError('Director request differs from the approved analysis')
        position+=1
        return True
    director.authorize=authorize
    original_annotate=director.annotate
    approved_revision=data.expected_revision
    def cached_annotate(inputs, selected_style, selected_context):
        payload=director.request_payload(inputs,selected_style,selected_context)
        digest=hashlib.sha256(json.dumps({'endpoint':director.endpoint_id,'revision':approved_revision,'payload':payload},sort_keys=True,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
        with Session() as db:
            cached=db.get(DirectorBatchCache,(chapter_id,digest))
            data=cached.annotations_json if cached else None
        if data is not None:
            annotations=IndexedAnnotations.model_validate_json(data)
            validate_indexed_batch(inputs,annotations)
            authorize(payload)
            return annotations
        annotations=original_annotate(inputs,selected_style,selected_context)
        validate_indexed_batch(inputs,annotations)
        with Session() as db:
            db.add(DirectorBatchCache(chapter_id=chapter_id,request_hash=digest,annotations_json=annotations.model_dump_json()))
            try: db.commit()
            except IntegrityError: db.rollback()  # Another request stored this exact batch.
        return annotations
    director.annotate=cached_annotate
    try:
        with provider_slot('director'):
            plan=director.analyze(chapter_id,source,style,context)
        if position!=len(batches): raise RuntimeError('Director did not complete the approved requests')
        if data.mode=='preserve' and not preserves_full_source(source,plan):
            raise RuntimeError('Director changed or omitted source text')
        if data.mode=='abridged': plan=abridge_plan(plan)
        with Session() as db:
            chapter=require(db,Chapter,chapter_id)
            persist_plan_revision(db,chapter,plan,data.expected_revision)
            if data.mode=='preserve': save_director_proposals(db,chapter,getattr(director,'generated_facts',[]))
            attempt=db.get(PaidDirectorAttempt,token);attempt.status='completed';attempt.reviewed_at=None
            db.execute(delete(DirectorBatchCache).where(DirectorBatchCache.chapter_id==chapter_id))
            db.commit()
            return paid_director_result(attempt)
    except Exception as exc:
        logging.warning('Paid Director analysis failed: %s',type(exc).__name__)
        with Session() as db:
            attempt=db.get(PaidDirectorAttempt,token)
            if attempt: attempt.status='uncertain';attempt.reviewed_at=None;db.commit()
        raise HTTPException(502,'Analysis may be billable; check its recovery status and the saved plan before retrying.') from exc

@app.get('/api/chapters/{chapter_id}')
def get_chapter(chapter_id: int):
    with Session() as db: return obj(require(db, Chapter, chapter_id))


@app.put('/api/chapters/{chapter_id}/source')
def update_chapter_source(chapter_id: int, data: ChapterSourceUpdate):
    """Correct imported source before any plan or production history exists."""
    with Session() as db:
        # Serialize the history check with analysis and job creation.
        db.execute(text('BEGIN IMMEDIATE'))
        chapter = require(db, Chapter, chapter_id)
        has_history = (db.scalar(select(PlanRevision.id).where(PlanRevision.chapter_id == chapter_id).limit(1)) is not None
            or db.scalar(select(Job.id).where(Job.chapter_id == chapter_id).limit(1)) is not None
            or db.scalar(select(ContinuityProposal.id).where(ContinuityProposal.chapter_id == chapter_id).limit(1)) is not None)
        if chapter.plan is not None or has_history:
            raise HTTPException(409, 'Source can only be changed before chapter analysis or production history exists')
        paid_active = db.scalar(select(PaidDirectorAttempt.token).where(PaidDirectorAttempt.chapter_id == chapter_id,
            PaidDirectorAttempt.status == 'intent', PaidDirectorAttempt.reviewed_at.is_(None)).limit(1))
        if paid_active: raise HTTPException(409, 'Wait for the paid analysis request to finish or resolve it before changing source')
        changed = db.execute(update(Chapter).where(Chapter.id == chapter_id, Chapter.plan.is_(None),
            Chapter.plan_revision == data.expected_revision).values(title=data.title, text=data.text,
            plan_revision=Chapter.plan_revision + 1))
        if not changed.rowcount:
            db.rollback(); raise HTTPException(409, 'Chapter changed elsewhere; reload before saving')
        db.commit(); db.refresh(chapter); return obj(chapter)


@app.post('/api/chapters/{chapter_id}/analyze')
def analyze_chapter(chapter_id: int, mode: Literal['preserve','abridged'] = 'preserve', expected_revision: int | None = Query(default=None, ge=0), only_if_unplanned: bool = False, autopilot_context: bool = False):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id); novel = require(db, Novel, chapter.novel_id)
        if expected_revision is not None and chapter.plan_revision != expected_revision:
            raise HTTPException(409, 'The plan changed since it was opened; reload before analyzing')
        if only_if_unplanned and chapter.plan:
            raise HTTPException(409, 'This chapter already has a production plan; reload before analyzing')
        preferences = provider_selections(db)
        if only_if_unplanned and (preferences['director'] or os.environ.get('DIRECTOR_PROVIDER', 'mock')).lower() in ('runpod','openai','anthropic'):
            raise HTTPException(403, 'Paid Directors require individual cost review and approval')
        try:
            with provider_slot('director'):
                director=configured_director(preferences['director'], preferences['local_config'])
                plan = director.analyze(chapter.id, chapter.text, novel.style, context_for_chapter(db, chapter, include_autopilot_proposals=autopilot_context))
        except DirectorInputLimitError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            logging.warning('Director failed: %s', type(exc).__name__)
            raise HTTPException(502, 'Director failed; check the provider and review the chapter.') from exc
        if mode == 'preserve' and not preserves_full_source(chapter.text,plan):
            raise HTTPException(422, 'Director changed or omitted source text; no plan was saved. Review the source or choose another Director.')
        if mode == 'abridged':
            try: plan=abridge_plan(plan)
            except ValueError as exc: raise HTTPException(400, str(exc)) from exc
        persist_plan_revision(db, chapter, plan, chapter.plan_revision)
        if mode=='preserve':
            save_director_proposals(db,chapter,getattr(director,'generated_facts',[]));db.commit()
        return plan
class CreativeEditRequest(BaseModel):
    expected_revision: int = Field(ge=0)
    scene_id: UUID
    instruction: str = Field(min_length=1, max_length=1000)

@app.post('/api/chapters/{chapter_id}/creative-proposal')
def creative_proposal(chapter_id:int,data:CreativeEditRequest):
    from ..services.creative_edit import propose_scene
    with Session() as db:
        chapter=require(db,Chapter,chapter_id)
        if chapter.plan_revision!=data.expected_revision: raise HTTPException(409,'The plan changed; reload before requesting a suggestion.')
        if not chapter.plan: raise HTTPException(400,'Save a production plan first.')
        plan=Plan.model_validate_json(chapter.plan)
        scene=next((item for item in plan.scenes if item.timeline_id==data.scene_id),None)
        if scene is None: raise HTTPException(404,'Scene not found in the saved plan.')
        novel=require(db,Novel,chapter.novel_id);style=novel.style
        preferences=provider_selections(db)
        provider=(preferences['director'] or os.environ.get('DIRECTOR_PROVIDER','mock')).lower()
        if provider not in ('ollama','local_chat'):
            raise HTTPException(400,'Select and configure an Ollama or local chat Director for creative suggestions. Paid Directors are not supported by this action.')
        try: director=configured_director(provider,preferences['local_config'])
        except ValueError as exc: raise HTTPException(400,str(exc)) from exc
    try:
        with provider_slot('director'): proposal=propose_scene(director,scene,style,data.instruction)
    except ValueError as exc: raise HTTPException(422,str(exc)) from exc
    except Exception as exc:
        logging.warning('Creative proposal failed: %s',type(exc).__name__)
        raise HTTPException(502,'The local Director could not create a suggestion; check its configuration and try again.') from exc
    return {'chapter_id':chapter_id,'scene_id':str(data.scene_id),'plan_revision':data.expected_revision,'proposal':proposal.model_dump(exclude_none=True)}


class PaidCreativeRequest(CreativeEditRequest):
    estimate_token: str = Field(pattern=r'^[0-9a-f]{64}$')
    max_cost: Decimal = Field(ge=0, le=1000000, max_digits=13, decimal_places=6)
    paid_confirmed: bool = False


def creative_quote(db, chapter, data):
    from ..services.creative_edit import paid_creative_payload
    if chapter.plan_revision != data.expected_revision:
        raise HTTPException(409, 'The plan changed; request a new estimate.')
    if not chapter.plan: raise HTTPException(400, 'Save a production plan first.')
    plan = Plan.model_validate_json(chapter.plan)
    scene = next((item for item in plan.scenes if item.timeline_id == data.scene_id), None)
    if scene is None: raise HTTPException(404, 'Scene not found.')
    preferences = provider_selections(db)
    provider = (preferences['director'] or os.environ.get('DIRECTOR_PROVIDER', 'mock')).lower()
    if provider not in ('openai', 'anthropic', 'runpod'):
        raise HTTPException(400, 'Select a configured paid Director for a paid suggestion.')
    try:
        director, pricing = (configured_openai_director() if provider == 'openai' else configured_anthropic_director() if provider == 'anthropic' else configured_runpod_director(preferences['local_config']))
        payload = paid_creative_payload(provider, director, scene, require(db, Novel, chapter.novel_id).style, data.instruction)
        units = len(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
        estimate = (units * pricing.input_micros_per_million_tokens + 999999) // 1000000
        estimate += (director.max_tokens * pricing.output_micros_per_million_tokens + 999999) // 1000000
        limit = configured_monthly_limit()
    except ValueError as exc:
        raise HTTPException(400, 'Check the selected Director model, pricing, endpoint and scene length.') from exc
    binding = {'chapter': chapter.id, 'revision': chapter.plan_revision, 'scene': str(data.scene_id),
               'provider': provider, 'endpoint': director.endpoint_id, 'payload': payload, 'pricing': pricing.model_dump(), 'limit': limit, 'estimate': estimate}
    token = hashlib.sha256(json.dumps(binding, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()
    return {'estimate_token': token, 'estimated_micros': estimate, 'monthly_reserved_micros': monthly_reserved(db),
            'monthly_limit_micros': limit, 'plan_revision': chapter.plan_revision, 'provider': provider}, (provider, director.endpoint_id, director.credential_env, payload)


@app.post('/api/chapters/{chapter_id}/paid-creative-proposal/estimate')
def estimate_paid_creative(chapter_id: int, data: CreativeEditRequest):
    with Session() as db:
        return creative_quote(db, require(db, Chapter, chapter_id), data)[0]


def creative_result(db, attempt):
    saved = db.get(PaidCreativeProposal, attempt.token)
    if not saved: raise HTTPException(404, 'Creative suggestion not found.')
    return {'token': attempt.token, 'chapter_id': attempt.chapter_id, 'scene_id': saved.scene_id,
            'plan_revision': attempt.plan_revision, 'status': attempt.status,
            'proposal': json.loads(saved.proposal_json) if saved.proposal_json else None}


@app.get('/api/paid-creative-proposals/{token}')
def paid_creative_status(token: UUID):
    with Session() as db:
        attempt = db.get(PaidDirectorAttempt, str(token))
        if not attempt: raise HTTPException(404, 'Creative suggestion not found.')
        return creative_result(db, attempt)


@app.post('/api/chapters/{chapter_id}/paid-creative-proposal')
def start_paid_creative(chapter_id: int, data: PaidCreativeRequest, idempotency_key: UUID = Header(alias='Idempotency-Key')):
    from ..services.creative_edit import request_paid_creative
    token = str(idempotency_key)
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        attempt = db.get(PaidDirectorAttempt, token)
        if attempt:
            if attempt.chapter_id != chapter_id or attempt.estimate_token != data.estimate_token:
                raise HTTPException(409, 'Recovery key belongs to a different request.')
            return creative_result(db, attempt)
        if not paid_generation_enabled() or not data.paid_confirmed:
            raise HTTPException(403, 'Enable and explicitly approve paid generation first.')
        active = db.scalar(select(PaidDirectorAttempt.token).where(PaidDirectorAttempt.chapter_id == chapter_id,
            PaidDirectorAttempt.status == 'intent', PaidDirectorAttempt.reviewed_at.is_(None)).limit(1))
        if active: raise HTTPException(409, 'Another Director request may still be running; check its status first.')
        quote, (provider, endpoint, credential_env, payload) = creative_quote(db, require(db, Chapter, chapter_id), data)
        if not os.environ.get(credential_env): raise HTTPException(400, 'Configure the selected Director credential on the backend.')
        if quote['estimate_token'] != data.estimate_token: raise HTTPException(409, 'Inputs changed; estimate again.')
        if dollars_to_micros(data.max_cost) < quote['estimated_micros']:
            raise HTTPException(400, 'The approved amount is below the estimate.')
        if quote['monthly_reserved_micros'] + quote['estimated_micros'] > quote['monthly_limit_micros']:
            raise HTTPException(400, 'The monthly reservation limit is too low.')
        db.add(PaidDirectorAttempt(token=token, chapter_id=chapter_id, estimate_token=data.estimate_token,
            estimate_micros=quote['estimated_micros'], plan_revision=data.expected_revision, status='intent'))
        db.add(PaidCreativeProposal(token=token, scene_id=str(data.scene_id)))
        db.commit()
    try:
        with provider_slot('director'): proposal = request_paid_creative(provider, endpoint, payload)
        with Session() as db:
            saved = db.get(PaidCreativeProposal, token)
            saved.proposal_json = proposal.model_dump_json(exclude_none=True)
            attempt = db.get(PaidDirectorAttempt, token); attempt.status = 'completed'
            db.commit()
            return creative_result(db, attempt)
    except Exception as exc:
        logging.warning('Paid creative suggestion failed: %s', type(exc).__name__)
        with Session() as db:
            attempt = db.get(PaidDirectorAttempt, token)
            if attempt: attempt.status = 'uncertain'; db.commit()
        raise HTTPException(502, 'Suggestion may be billable. Check its status and provider history before retrying.') from exc

class AutomaticDialogueRequest(BaseModel):
    expected_revision:int=Field(ge=0,le=9223372036854775806)
    plan:Plan
    use_local_model:bool=False

@app.post('/api/chapters/{chapter_id}/automatic-dialogue')
def automatic_dialogue(chapter_id:int,data:AutomaticDialogueRequest):
    from ..agents.director.dialogue_pass import collect_lines, local_annotations, apply_annotations, combine_source_candidates
    from ..services.reference_vision import VisionBusyError
    with Session() as db:
        chapter=require(db,Chapter,chapter_id)
        if chapter.plan_revision!=data.expected_revision:raise HTTPException(409,'The plan changed; reload before directing dialogue.')
        if any(scene.chapter_id!=chapter_id for scene in data.plan.scenes):raise HTTPException(400,'Scene chapter ID mismatch.')
        require_manageable_plan(data.plan)
        index=name_index(db,chapter.novel_id,chapter.number)
        character_names={c.id:c.name for c in db.scalars(select(Character).where(Character.novel_id==chapter.novel_id))}
        names={name:character_names[next(iter(ids))] for name,ids in index.items() if len(ids)==1 and next(iter(ids)) in character_names}
        display_names=sorted(set(names.values()),key=str.casefold)[:100]
        config=provider_selections(db)['local_config']
    try:
        lines,skipped=collect_lines(data.plan)
        if not lines:raise ValueError('No eligible narration was found. Existing dialogue and subtitle overrides are preserved.')
        annotations=local_annotations(lines,display_names,config) if data.use_local_model else []
        annotations=combine_source_candidates(lines,annotations)
        plan,count=apply_annotations(data.plan,lines,annotations,names)
        if not count:raise ValueError('The scan did not find clearly supported dialogue. No plan was saved; review the text or try another approach.')
    except VisionBusyError as exc:raise HTTPException(409,str(exc)) from exc
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    except Exception as exc:
        logging.warning('Local dialogue analysis failed: %s',type(exc).__name__)
        raise HTTPException(503,'Local dialogue analysis failed. Check Ollama and the installed dialogue model; no plan was saved.') from exc
    with Session() as db:
        chapter=require(db,Chapter,chapter_id)
        version=persist_plan_revision(db,chapter,plan,data.expected_revision)
    return {'chapter_id':chapter_id,'current_revision':version,'dialogue_segments':count,'skipped_narration_segments':skipped}

@app.put('/api/chapters/{chapter_id}/plan')
def save_plan(chapter_id: int, plan: Plan):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        persist_plan_revision(db, chapter, plan, chapter.plan_revision)
        return plan
class CharacterCandidateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=200000)

class CharacterCandidateImport(BaseModel):
    names: list[CharacterCreate] = Field(min_length=1, max_length=100)

@app.post('/api/novels/{novel_id}/character-candidates')
def character_candidates(novel_id: int, data: CharacterCandidateRequest):
    from ..services.character_candidates import extract_candidates
    with Session() as db:
        require(db, Novel, novel_id)
        existing = name_index(db, novel_id)
        return [{**candidate, 'already_exists': normalize_name(candidate['name']) in existing}
                for candidate in extract_candidates(data.text)]

@app.post('/api/novels/{novel_id}/character-candidates/import')
def import_character_candidates(novel_id: int, data: CharacterCandidateImport):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        require(db, Novel, novel_id)
        characters = list(db.scalars(select(Character).where(Character.novel_id == novel_id)))
        index = name_index(db, novel_id)
        preferences = provider_selections(db)
        default_voice = (preferences['voice'] or os.environ.get('VOICE_PROVIDER', 'system')).lower()
        settings = None
        if default_voice == 'openai_realtime':
            try: settings = configured_voice_settings(default_voice, preferences['local_config'])
            except ValueError: pass
        added=[]; skipped=[]
        for item in data.names:
            name=item.name; normalized=normalize_name(name)
            if normalized == normalize_name('Narrator') or normalized in index:
                skipped.append(name); continue
            character=create_character_with_voice(db, novel_id, name, characters, default_voice, settings)
            characters.append(character); index[normalized]={character.id}; added.append({'id':character.id,'name':character.name})
        db.commit()
        return {'added':added,'skipped':skipped}

@app.get('/api/novels/{novel_id}/character-suggestions')
def character_suggestions(novel_id: int, name: str = Query(min_length=1, max_length=200)):
    with Session() as db:
        require(db, Novel, novel_id)
        return suggest_characters(db, novel_id, name)

@app.get('/api/novels/{novel_id}/characters')
def characters(novel_id: int):
    with Session() as db:
        require(db, Novel, novel_id)
        rows = list(db.execute(select(Character, CharacterReference.image_asset_id).outerjoin(CharacterReference, CharacterReference.character_id == Character.id).where(Character.novel_id == novel_id)))
        preferences = provider_selections(db)
        default_voice = (preferences['voice'] or os.environ.get('VOICE_PROVIDER', 'system')).lower()
        mapping = None
        if any((character.voice_provider or default_voice) == 'openai_realtime' for character, _ in rows):
            try: mapping = configured_voice_settings('openai_realtime', preferences['local_config']).openai_realtime_voice_map
            except ValueError: pass
        result = []
        for character, image_id in rows:
            identity = None
            narrator_match = None
            if mapping and (character.voice_provider or default_voice) == 'openai_realtime':
                resolved = resolve_openai_voice_id(character.voice_id, mapping)
                if resolved:
                    identity = 'openai_realtime:' + resolved
                    narrator_match = default_voice == 'openai_realtime' and resolved == resolve_openai_voice_id('en-us', mapping)
            result.append({**obj(character), 'reference_image_id': image_id,
                           'effective_voice_identity': identity, 'matches_narrator_voice': narrator_match})
        return result

@app.post('/api/novels/{novel_id}/characters', status_code=201)
def create_character(novel_id: int, data: CharacterCreate):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        require(db, Novel, novel_id)
        if normalize_name(data.name) == normalize_name('Narrator') or normalize_name(data.name) in name_index(db, novel_id):
            raise HTTPException(409, 'A character or alias already uses this name')
        characters = list(db.scalars(select(Character).where(Character.novel_id == novel_id)))
        preferences = provider_selections(db)
        default_voice = (preferences['voice'] or os.environ.get('VOICE_PROVIDER', 'system')).lower()
        settings = None
        if default_voice == 'openai_realtime':
            try: settings = configured_voice_settings(default_voice, preferences['local_config'])
            except ValueError: pass
        character = create_character_with_voice(db, novel_id, data.name, characters, default_voice, settings)
        db.commit(); db.refresh(character)
        return obj(character)


@app.get('/api/characters/{character_id}/profile')
def character_profile(character_id: int):
    with Session() as db:
        require(db, Character, character_id)
        profile = db.get(CharacterProfile, character_id)
        aliases = list(db.scalars(select(CharacterAlias).where(CharacterAlias.character_id == character_id).order_by(CharacterAlias.id)))
        return {'profile': json.loads(profile.profile_json) if profile else {}, 'revision': profile.revision if profile else 0, 'aliases': [obj(alias) for alias in aliases]}

@app.put('/api/characters/{character_id}/profile')
def update_character_profile(character_id: int, data: CharacterProfileWrite):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        require(db, Character, character_id)
        profile = db.get(CharacterProfile, character_id)
        revision = profile.revision if profile else 0
        if data.expected_revision is not None and data.expected_revision != revision:
            raise HTTPException(409, 'Character profile changed; reload it before saving')
        # Older clients cannot submit the newer relationship field. Preserve it
        # rather than silently deleting the user's notes on a legacy save.
        previous = json.loads(profile.profile_json) if profile else {}
        values = data.model_dump(exclude={'expected_revision'})
        if 'relationships' not in data.model_fields_set and 'relationships' in previous:
            values['relationships'] = previous['relationships']
        if not profile: profile = CharacterProfile(character_id=character_id, revision=0); db.add(profile)
        profile.profile_json = json.dumps(values, ensure_ascii=False)
        profile.revision = revision + 1
        db.commit()
        return {**values, 'revision': profile.revision}

@app.post('/api/characters/{character_id}/aliases', status_code=201)
def add_character_alias(character_id: int, data: CharacterAliasWrite):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        character = require(db, Character, character_id)
        normalized = normalize_name(data.name)
        if len(normalized) > 200: raise HTTPException(422, 'Normalized alias is too long')
        if normalize_name('Narrator') == normalized: raise HTTPException(409, 'Narrator is reserved')
        if name_index(db, character.novel_id).get(normalized): raise HTTPException(409, 'This name or alias is already in use in this novel')
        alias = CharacterAlias(novel_id=character.novel_id, character_id=character_id, name=data.name, normalized=normalized, known_from=data.known_from)
        db.add(alias)
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'This alias is already in use in this novel') from exc
        return obj(alias)

@app.patch('/api/characters/{character_id}/aliases/{alias_id}')
def update_character_alias(character_id: int, alias_id: int, data: CharacterAliasWrite):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        character = require(db, Character, character_id)
        alias = require(db, CharacterAlias, alias_id)
        if alias.character_id != character.id: raise HTTPException(404, 'Alias not found for this character')
        if data.expected_revision is not None and data.expected_revision != alias.revision:
            raise HTTPException(409, 'Alias changed; reload it before saving')
        if normalize_name(data.name) != alias.normalized: raise HTTPException(400, 'Changing the alias name requires creating a new alias')
        alias.known_from = data.known_from
        alias.revision += 1
        db.commit(); return obj(alias)

@app.delete('/api/characters/{character_id}/aliases/{alias_id}', status_code=204)
def remove_character_alias(character_id: int, alias_id: int, expected_revision: int | None = Query(default=None, ge=0)):
    from fastapi import Response
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        require(db, Character, character_id)
        alias = require(db, CharacterAlias, alias_id)
        if alias.character_id != character_id: raise HTTPException(404, 'Alias not found for this character')
        if expected_revision is not None and expected_revision != alias.revision:
            raise HTTPException(409, 'Alias changed; reload it before removing')
        db.delete(alias); db.commit()
    return Response(status_code=204)

def reference_job_object(job):
    return {'id':job.id, 'character_id':job.character_id, 'status':job.status, 'error':job.error,
            'reference_id':job.reference_id, 'cancel_requested':bool(job.cancel_requested), 'created_at':job.created_at}

@app.get('/api/characters/{character_id}/reference-jobs')
def character_reference_jobs(character_id: int, before_id: int | None = Query(default=None, gt=0, le=9223372036854775807), limit: int = Query(default=20, ge=1, le=100)):
    with Session() as db:
        require(db, Character, character_id)
        query=select(ReferenceGenerationJob).where(ReferenceGenerationJob.character_id == character_id)
        if before_id is not None: query=query.where(ReferenceGenerationJob.id < before_id)
        return [reference_job_object(job) for job in db.scalars(query.order_by(ReferenceGenerationJob.id.desc()).limit(limit))]

@app.get('/api/reference-jobs/{job_id}')
def get_reference_job(job_id: int):
    with Session() as db:
        return reference_job_object(require(db,ReferenceGenerationJob,job_id))

class PaidReferenceApproval(BaseModel):
    estimate_token: str = Field(pattern=r'^[0-9a-f]{64}$')
    max_cost: Decimal = Field(ge=0, le=1000000, max_digits=13, decimal_places=6)
    paid_confirmed: bool = False

def reference_inputs(db, character_id, autopilot_context=False):
    character = require(db, Character, character_id)
    novel = require(db, Novel, character.novel_id)
    preferences = provider_selections(db)
    try: settings = configured_image_settings(preferences['image'], preferences['local_config'])
    except ValueError as exc: raise HTTPException(400, 'Invalid image configuration; check the selected provider and backend settings.') from exc
    profile = db.get(CharacterProfile, character.id)
    data = json.loads(profile.profile_json) if profile else {}
    details = '; '.join(str(data.get(field, '')) for field in ('appearance','apparent_age','hair','eyes','clothing') if data.get(field))
    if autopilot_context:
        from ..agents.continuity.memory import reference_appearance_context
        details += '; source-supported unreviewed appearance: ' + reference_appearance_context(db,character)
    prompt = (f'{novel.style}. Character reference sheet: {character.name}. {character.description}. {details}. '
              'Show the same character in front, side, and back views, with varied expressions and poses. Clear consistent costume, neutral background.')[:8000]
    return character, settings, prompt

def reference_quote(db, character_id, settings, prompt):
    if settings.provider != 'runpod': raise HTTPException(400, 'RunPod image generation must be selected for this estimate')
    try: limit = configured_monthly_limit()
    except ValueError as exc: raise HTTPException(400, 'Configure a monthly budget on the backend') from exc
    binding={'character_id':character_id,'settings':settings.model_dump(),'prompt':prompt,'monthly_limit':limit}
    token=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'estimate_token':token,'estimate_micros':settings.price_micros,'monthly_limit_micros':limit,'monthly_reserved_micros':monthly_reserved(db)}

@app.get('/api/characters/{character_id}/reference-estimate')
def estimate_reference(character_id: int):
    with Session() as db:
        _,settings,prompt=reference_inputs(db,character_id)
        return reference_quote(db,character_id,settings,prompt)

@app.post('/api/characters/{character_id}/reference-jobs', status_code=202)
def create_reference_job(character_id: int, approval: PaidReferenceApproval | None = None, idempotency_key: UUID | None = Header(default=None, alias='Idempotency-Key'), autopilot_context: bool = False):
    with Session() as db:
        scope=f'reference-job:{character_id}';payload={'character_id':character_id}
        if approval is not None: payload['approval']=approval.model_dump(mode='json')
        if autopilot_context: payload['autopilot_context']=True
        receipt=begin_creation(db,idempotency_key,scope,payload)
        if receipt:return reference_job_object(receipt_resources(db,receipt)[0])
        character,settings,prompt=reference_inputs(db,character_id,autopilot_context)
        quote=None
        if settings.provider == 'runpod':
            if not idempotency_key: raise HTTPException(400, 'A recovery key is required for paid generation')
            if not paid_generation_enabled(): raise HTTPException(403, 'Paid generation is disabled in backend configuration')
            if not os.environ.get('RUNPOD_API_KEY'): raise HTTPException(400, 'Configure the RunPod credential on the backend')
            if not approval or not approval.paid_confirmed: raise HTTPException(400, 'Review and confirm the paid reference estimate')
            quote=reference_quote(db,character_id,settings,prompt)
            if approval.estimate_token != quote['estimate_token']: raise HTTPException(409, 'Reference settings changed; review a new estimate')
            if dollars_to_micros(approval.max_cost)<quote['estimate_micros']: raise HTTPException(400, 'Reference limit is below the estimate')
            if quote['monthly_reserved_micros']+quote['estimate_micros']>quote['monthly_limit_micros']: raise HTTPException(400, 'Monthly reservation limit is too low for this reference')
        elif settings.provider not in ('mock', 'comfyui'):
            raise HTTPException(403, 'Reference-sheet generation is unavailable for this provider')
        job = ReferenceGenerationJob(character_id=character.id, status='queued', prompt=prompt, image_config=settings.model_dump_json(),creation_marker=str(idempotency_key) if idempotency_key else None)
        db.add(job)
        try:
            db.flush()
            if quote: db.add(PaidReferenceAttempt(job_id=job.id,estimate_micros=quote['estimate_micros'],monthly_limit_micros=quote['monthly_limit_micros']))
            save_receipt(db,idempotency_key,scope,payload,[job.id]);db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'A reference-sheet job is already active for this character') from exc
        return reference_job_object(job)

@app.post('/api/reference-jobs/{job_id}/cancel')
def cancel_reference_job(job_id: int):
    with Session() as db:
        require(db, ReferenceGenerationJob, job_id)
        queued=db.execute(update(ReferenceGenerationJob).where(ReferenceGenerationJob.id==job_id, ReferenceGenerationJob.status=='queued')
                          .values(status='cancelled',cancel_requested=1))
        if not queued.rowcount:
            running=db.execute(update(ReferenceGenerationJob).where(ReferenceGenerationJob.id==job_id, ReferenceGenerationJob.status=='running')
                               .values(cancel_requested=1))
            if not running.rowcount: raise HTTPException(409, 'Reference job is not active')
        db.commit()
        job=db.get(ReferenceGenerationJob,job_id); db.refresh(job)
        return reference_job_object(job)

@app.post('/api/reference-jobs/{job_id}/retry')
def retry_reference_job(job_id: int, idempotency_key: UUID | None = Header(default=None, alias='Idempotency-Key')):
    with Session() as db:
        scope=f'reference-retry:{job_id}';payload={'job_id':job_id}
        receipt=begin_creation(db,idempotency_key,scope,payload)
        if receipt:return reference_job_object(receipt_resources(db,receipt)[0])
        require(db, ReferenceGenerationJob, job_id)
        try:
            changed=db.execute(update(ReferenceGenerationJob).where(ReferenceGenerationJob.id==job_id, ReferenceGenerationJob.status.in_(['failed','cancelled']))
                               .values(status='queued',cancel_requested=0,error=None,retry_marker=str(idempotency_key) if idempotency_key else None))
            if not changed.rowcount: raise HTTPException(409, 'Only failed or cancelled reference jobs can be retried')
            paid_attempt=db.get(PaidReferenceAttempt,job_id)
            if paid_attempt: paid_attempt.reviewed_at=None
            save_receipt(db,idempotency_key,scope,payload,[job_id])
            db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'Another reference-sheet job is active for this character') from exc
        job=db.get(ReferenceGenerationJob,job_id);db.refresh(job)
        return reference_job_object(job)

@app.get('/api/chapters/{chapter_id}/available-character-aliases')
def chapter_available_character_aliases(chapter_id: int):
    """Only return reviewed identity links that are known by this chapter."""
    with Session() as db:
        chapter=require(db,Chapter,chapter_id)
        rows=db.execute(select(StoryEntity.name,StoryEntity.known_from,CharacterAlias.name,CharacterAlias.known_from)
            .join(CharacterAlias,CharacterAlias.character_id==StoryEntity.character_id)
            .where(StoryEntity.novel_id==chapter.novel_id,CharacterAlias.novel_id==chapter.novel_id,
                   StoryEntity.category=='character',StoryEntity.known_from<=chapter.number,
                   CharacterAlias.known_from.is_not(None),CharacterAlias.known_from<=chapter.number)
            .order_by(StoryEntity.id,CharacterAlias.id))
        return [{'name':name,'entity_known_from':entity_start,'alias':alias,'known_from':alias_start}
                for name,entity_start,alias,alias_start in rows]

@app.get('/api/chapters/{chapter_id}/available-references')
def chapter_available_references(chapter_id: int):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        rows = db.execute(select(CharacterReferenceItem, Character).join(Character, Character.id == CharacterReferenceItem.character_id)
            .join(ImageAsset, ImageAsset.id == CharacterReferenceItem.image_asset_id)
            .where(Character.novel_id == chapter.novel_id, ImageAsset.novel_id == chapter.novel_id, or_(CharacterReferenceItem.approved == 1, CharacterReferenceItem.autopilot_authorized == 1),
                   CharacterReferenceItem.start_chapter.is_not(None), CharacterReferenceItem.start_chapter <= chapter.number,
                   or_(CharacterReferenceItem.end_chapter.is_(None), CharacterReferenceItem.end_chapter >= chapter.number))
            .order_by(Character.name, CharacterReferenceItem.id))
        return [{**obj(item), 'character_name':character.name} for item, character in rows]

@app.get('/api/characters/{character_id}/references')
def list_character_references(character_id: int):
    with Session() as db:
        require(db, Character, character_id)
        primary=db.get(CharacterReference,character_id)
        return [{**obj(item),'is_primary':bool(primary and primary.image_asset_id==item.image_asset_id)}
                for item in db.scalars(select(CharacterReferenceItem).where(CharacterReferenceItem.character_id == character_id).order_by(CharacterReferenceItem.id))]

class PrimaryReferenceWrite(BaseModel):
    item_id:int=Field(gt=0)
    expected_revision:int=Field(ge=0)

@app.put('/api/characters/{character_id}/primary-reference')
def set_primary_reference(character_id:int,data:PrimaryReferenceWrite):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        character=require(db,Character,character_id)
        item=require(db,CharacterReferenceItem,data.item_id)
        if item.character_id!=character.id:raise HTTPException(404,'Reference not found for this character')
        if item.revision!=data.expected_revision:raise HTTPException(409,'Reference changed; reload before selecting it')
        if not item.approved or item.start_chapter is None:
            raise HTTPException(400,'Approve the reference and set its starting chapter first')
        image=require(db,ImageAsset,item.image_asset_id)
        if image.novel_id!=character.novel_id:raise HTTPException(400,'Reference image belongs to another project')
        primary=db.get(CharacterReference,character.id)
        if primary:primary.image_asset_id=image.id
        else:db.add(CharacterReference(character_id=character.id,image_asset_id=image.id))
        db.commit()
        return {'character_id':character.id,'item_id':item.id,'image_asset_id':image.id}

@app.get('/api/characters/{character_id}/affected-scenes')
def character_affected_scenes(character_id:int,reference_id:int|None=Query(default=None,gt=0)):
    with Session() as db:
        character=require(db,Character,character_id)
        reference=require(db,CharacterReferenceItem,reference_id) if reference_id is not None else None
        if reference and reference.character_id!=character.id:raise HTTPException(404,'Reference not found for this character')
        scenes=[];unavailable=[]
        for chapter in db.scalars(select(Chapter).where(Chapter.novel_id==character.novel_id).order_by(Chapter.number)):
            if reference and (reference.start_chapter is None or chapter.number<reference.start_chapter or
                              (reference.end_chapter is not None and chapter.number>reference.end_chapter)):continue
            if not chapter.plan:continue
            try:plan=Plan.model_validate_json(chapter.plan)
            except ValueError:
                unavailable.append(chapter.id);continue
            index=name_index(db,character.novel_id,chapter.number)
            for scene in plan.scenes:
                names=[*scene.characters,*[segment.speaker for segment in scene.segments]]
                if not any(index.get(normalize_name(name))=={character.id} for name in names):continue
                scenes.append({'chapter_id':chapter.id,'chapter_number':chapter.number,'chapter_title':chapter.title,
                    'plan_revision':chapter.plan_revision,
                    'scene_id':str(scene.timeline_id),'description':scene.description,'image_asset_id':scene.image_asset_id,
                    'reference_item_id':scene.reference_item_id,'animation_planned':bool(scene.animation_priority and scene.animation_prompt)})
        return {'character_id':character.id,'reference_id':reference_id,'scenes':scenes,'unavailable_chapter_ids':unavailable}

class ReferenceBatchChapter(BaseModel):
    chapter_id:int=Field(gt=0)
    expected_revision:int=Field(ge=0)
    scene_ids:list[UUID]=Field(min_length=1,max_length=100)

class ReferenceBatchPrepare(BaseModel):
    expected_reference_revision:int=Field(ge=0)
    chapters:list[ReferenceBatchChapter]=Field(min_length=1,max_length=100)
    replace_existing:bool=False

@app.post('/api/characters/{character_id}/references/{reference_id}/prepare-batch')
def prepare_reference_batch(character_id:int,reference_id:int,data:ReferenceBatchPrepare):
    """Atomically prepare selected plans; paid generation is authorized separately."""
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        character=require(db,Character,character_id);ref=require(db,CharacterReferenceItem,reference_id)
        if ref.character_id!=character.id:raise HTTPException(404,'Reference not found for this character')
        if ref.revision!=data.expected_reference_revision:raise HTTPException(409,'Reference changed; reload it before preparing scenes')
        if not ref.approved or ref.start_chapter is None:raise HTTPException(400,'Approve the reference and set its starting chapter first')
        prefs=provider_selections(db);image_provider=(prefs['image'] or os.environ.get('IMAGE_PROVIDER','mock')).lower()
        if image_provider not in ('comfyui','runpod'):raise HTTPException(400,'Reference conditioning requires ComfyUI or compatible RunPod image generation')
        chapter_ids=[item.chapter_id for item in data.chapters]
        if len(set(chapter_ids))!=len(chapter_ids):raise HTTPException(400,'Each chapter must occur once')
        prepared=[]
        for selected in data.chapters:
            chapter=require(db,Chapter,selected.chapter_id)
            if chapter.novel_id!=character.novel_id:raise HTTPException(404,'Chapter not found in this novel')
            if chapter.plan_revision!=selected.expected_revision:raise HTTPException(409,'A chapter plan changed; find affected scenes again')
            if not chapter.plan:raise HTTPException(400,'A selected chapter has no plan')
            if chapter.number<ref.start_chapter or (ref.end_chapter is not None and chapter.number>ref.end_chapter):raise HTTPException(400,'Reference is outside a selected chapter range')
            if len(set(selected.scene_ids))!=len(selected.scene_ids):raise HTTPException(400,'Scene IDs must be distinct')
            plan=Plan.model_validate_json(chapter.plan);by_id={scene.timeline_id:scene for scene in plan.scenes}
            index=name_index(db,character.novel_id,chapter.number)
            for scene_id in selected.scene_ids:
                scene=by_id.get(scene_id)
                if not scene or not any(index.get(normalize_name(name))=={character.id} for name in [*scene.characters,*[segment.speaker for segment in scene.segments]]):
                    raise HTTPException(409,'A selected scene no longer identifies this character; refresh the selection')
                if scene.parallax_mask_asset_id is not None:raise HTTPException(400,'Remove the parallax mask before replacing its illustration')
                if (scene.image_asset_id is not None or (scene.reference_item_id is not None and scene.reference_item_id!=ref.id)) and not data.replace_existing:
                    raise HTTPException(409,'A selected scene has a manual illustration or reference; explicitly confirm replacement')
                if scene.reference_item_id==ref.id and scene.image_asset_id is None:
                    raise HTTPException(400,'A selected scene already uses this reference. Use scene regeneration for a fresh variation.')
                scene.reference_item_id=ref.id;scene.image_asset_id=None;scene.animation_candidate_id=None;scene.animation_candidate_seconds=None
            serialized=plan.model_dump_json();chapter.plan=serialized;chapter.plan_revision+=1;chapter.status='review'
            db.add(PlanRevision(chapter_id=chapter.id,version=chapter.plan_revision,plan_json=serialized))
            prepared.append({'chapter_id':chapter.id,'plan_revision':chapter.plan_revision,'scene_ids':[str(item) for item in selected.scene_ids]})
        try:db.commit()
        except IntegrityError as exc:
            db.rollback();raise HTTPException(409,'A chapter changed while preparing the batch') from exc
        return {'character_id':character.id,'reference_id':ref.id,'chapters':prepared,'note':'Plans prepared; start Autopilot for the existing project and review its estimates and authorization. No generation was started.'}

def save_reference_item(db, character, data, item=None):
    image = db.get(ImageAsset, data.image_asset_id)
    if not image or image.novel_id != character.novel_id:
        raise HTTPException(400, 'Choose an illustration from this novel')
    legacy = db.get(CharacterReference, character.id)
    if item is None:
        item = CharacterReferenceItem(character_id=character.id, image_asset_id=image.id)
        db.add(item)
    else:
        if data.expected_revision is not None and data.expected_revision != item.revision:
            raise HTTPException(409, 'Reference changed since it was loaded; reload it before saving')
        item.revision += 1
        item.autopilot_authorized = 0  # A manual save supersedes the automatic selection.
    if item.id and legacy and legacy.image_asset_id == item.image_asset_id and (not data.approved or data.image_asset_id != item.image_asset_id):
        db.delete(legacy)
    if item.id and item.image_asset_id != image.id:
        item.generation_json = None
    for key, value in data.model_dump(exclude={'expected_revision'}).items(): setattr(item, key, value)
    try: db.commit()
    except IntegrityError as exc:
        db.rollback(); raise HTTPException(409, 'This illustration is already in the character reference library') from exc
    return obj(item)

@app.post('/api/characters/{character_id}/references', status_code=201)
def add_character_reference_item(character_id: int, data: ReferenceItemWrite):
    with Session() as db:
        return save_reference_item(db, require(db, Character, character_id), data)

@app.post('/api/characters/{character_id}/references/{item_id}/analyze-image')
def analyze_character_reference_image(character_id:int,item_id:int):
    from ..services.reference_vision import analyze_reference_image, VisionBusyError
    with Session() as db:
        character=require(db,Character,character_id);item=require(db,CharacterReferenceItem,item_id)
        if item.character_id!=character_id:raise HTTPException(404,'Reference not found for this character')
        image=require(db,ImageAsset,item.image_asset_id)
        if image.novel_id!=character.novel_id:raise HTTPException(404,'Illustration not found in this novel')
        path=(ROOT/image.path).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():raise HTTPException(404,'Illustration file not found')
        config=provider_selections(db)['local_config']
    try:analysis=analyze_reference_image(path,config)
    except VisionBusyError as exc:raise HTTPException(409,str(exc)) from exc
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    except Exception as exc:
        logging.warning('Local reference image analysis failed: %s',type(exc).__name__)
        raise HTTPException(503,'Local image analysis failed. Start Ollama and install or select a vision model in Settings.') from exc
    return {'character_id':character_id,'reference_id':item_id,'image_asset_id':image.id,**analysis.model_dump()}

@app.put('/api/characters/{character_id}/references/{item_id}')
def update_character_reference_item(character_id: int, item_id: int, data: ReferenceItemWrite):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        character = require(db, Character, character_id); item = require(db, CharacterReferenceItem, item_id)
        if item.character_id != character_id: raise HTTPException(404, 'Reference not found for this character')
        return save_reference_item(db, character, data, item)

@app.delete('/api/characters/{character_id}/references/{item_id}', status_code=204)
def delete_character_reference_item(character_id: int, item_id: int, expected_revision: int | None = Query(default=None, ge=0)):
    from fastapi import Response
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        require(db, Character, character_id); item = require(db, CharacterReferenceItem, item_id)
        if item.character_id != character_id: raise HTTPException(404, 'Reference not found for this character')
        if expected_revision is not None and expected_revision != item.revision:
            raise HTTPException(409, 'Reference changed since it was loaded; reload it before removing')
        legacy = db.get(CharacterReference, character_id)
        if legacy and legacy.image_asset_id == item.image_asset_id: db.delete(legacy)
        db.execute(update(ReferenceGenerationJob).where(ReferenceGenerationJob.reference_id == item.id).values(reference_id=None))
        db.delete(item); db.commit()
    return Response(status_code=204)

@app.put('/api/characters/{character_id}/reference')
def update_character_reference(character_id: int, data: CharacterReferenceUpdate):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        character = require(db, Character, character_id)
        reference = db.get(CharacterReference, character_id)
        if data.image_asset_id is not None:
            image = db.get(ImageAsset, data.image_asset_id)
            if not image or image.novel_id != character.novel_id:
                raise HTTPException(400, 'Choose an illustration from this novel')
        old_id = reference.image_asset_id if reference else None
        if old_id is not None and old_id != data.image_asset_id:
            old_item = db.scalar(select(CharacterReferenceItem).where(CharacterReferenceItem.character_id == character_id, CharacterReferenceItem.image_asset_id == old_id))
            if old_item and old_item.approved:
                old_item.approved = 0; old_item.revision += 1
        if data.image_asset_id is None:
            if reference: db.delete(reference)
        else:
            if reference: reference.image_asset_id = image.id
            else: db.add(CharacterReference(character_id=character.id, image_asset_id=image.id))
            item = db.scalar(select(CharacterReferenceItem).where(CharacterReferenceItem.character_id == character_id, CharacterReferenceItem.image_asset_id == image.id))
            if item:
                if not item.approved:
                    item.approved = 1; item.revision += 1
            else: db.add(CharacterReferenceItem(character_id=character_id, image_asset_id=image.id, label='Legacy reference', approved=1))
        db.commit()
        return {'character_id': character_id, 'reference_image_id': data.image_asset_id}

@app.get('/api/characters/{character_id}')
def get_character(character_id: int):
    with Session() as db: return obj(require(db, Character, character_id))

@app.put('/api/characters/{character_id}')
def update_character(character_id: int, data: CharacterUpdate):
    with Session() as db:
        character=require(db, Character, character_id)
        provider=data.voice_provider if 'voice_provider' in data.model_fields_set else character.voice_provider
        provider=(provider or provider_selections(db)['voice'] or os.environ.get('VOICE_PROVIDER','system')).lower()
        direct_eleven=resolve_voice_id(data.voice_id,{}) if data.voice_id.startswith(DIRECT_PREFIX) else None
        direct_runpod=resolve_runpod_voice_id(data.voice_id,{}) if data.voice_id.startswith(RUNPOD_VOICE_PREFIX) else None
        direct_openai=resolve_openai_voice_id(data.voice_id,{}) if data.voice_id.startswith(OPENAI_VOICE_PREFIX) else None
        if data.voice_id not in VOICES and not ((provider=='elevenlabs' and direct_eleven) or (provider=='runpod_voice' and direct_runpod) or (provider=='openai_realtime' and direct_openai)):
            raise HTTPException(400, 'Choose a shared voice slot or a valid voice ID for the selected provider')
        values={'description':data.description, 'voice_id':data.voice_id, 'revision':Character.revision+1}
        if data.speaking_rate is not None: values['speaking_rate']=data.speaking_rate
        if 'voice_provider' in data.model_fields_set: values['voice_provider']=data.voice_provider
        conditions=[Character.id==character_id]
        if data.expected_revision is not None: conditions.append(Character.revision==data.expected_revision)
        changed=db.execute(update(Character).where(*conditions).values(**values))
        if not changed.rowcount:
            db.rollback();raise HTTPException(409, 'Character changed elsewhere; review the current version before saving')
        db.commit()
        c=db.get(Character,character_id);db.refresh(c);return obj(c)
VoicePreviewEmotion = Literal['neutral', 'anger', 'fear', 'sadness', 'excitement', 'confidence', 'whispering', 'shouting', 'suspense', 'exhaustion']

def voice_preview_configuration(character_id: int, emotion: VoicePreviewEmotion = 'neutral'):
    with Session() as db:
        character = require(db, Character, character_id)
        name, voice, rate, provider_override = character.name, character.voice_id, character.speaking_rate, character.voice_provider
        preferences = provider_selections(db)
    try: voice_settings = configured_voice_settings(provider_override or preferences['voice'], preferences['local_config'])
    except ValueError as exc: raise HTTPException(400, 'Invalid voice configuration; check the selected provider and local voice settings.') from exc
    if voice.startswith(DIRECT_PREFIX) and voice_settings.provider!='elevenlabs':
        raise HTTPException(400, 'This character uses an ElevenLabs voice ID; select ElevenLabs or choose a shared voice slot')
    if voice.startswith(RUNPOD_VOICE_PREFIX) and voice_settings.provider!='runpod_voice':
        raise HTTPException(400, 'This character uses a RunPod voice ID; select RunPod or choose a shared voice slot')
    if voice.startswith(OPENAI_VOICE_PREFIX) and voice_settings.provider!='openai_realtime':
        raise HTTPException(400, 'This character uses an OpenAI voice ID; select OpenAI or choose a shared voice slot')
    content = f'I am {name}. This is a preview of my voice.'
    key = hashlib.sha256(('voice-preview-v2:' + voice + ':' + str(rate) + ':' + content).encode()).hexdigest()
    if voice_settings.provider != 'system': key = hashlib.sha256((key + voice_settings.cache_json()).encode()).hexdigest()
    if emotion != 'neutral': key = hashlib.sha256((key + ':emotion:' + emotion).encode()).hexdigest()
    return content, voice, rate, voice_settings, key

class PaidPreviewCreate(BaseModel):
    estimate_token: str = Field(pattern=r'^[0-9a-f]{64}$')
    max_cost: Decimal = Field(ge=0, le=1000000, max_digits=13, decimal_places=6)
    paid_confirmed: bool = False
    emotion: Literal['neutral', 'anger', 'fear', 'sadness', 'excitement', 'surprise'] = 'neutral'

class RunpodPreviewSnapshot(BaseModel):
    content: str = Field(min_length=1,max_length=5000)
    voice: str = Field(min_length=1,max_length=256)
    speed: float = Field(ge=0.65,le=1.5,allow_inf_nan=False)
    emotion: Literal['neutral','anger','fear','sadness','excitement','surprise']
    voice_map: dict[str,str]

def paid_preview_quote(db, character_id, emotion='neutral'):
    from ..providers.elevenlabs_voice import ElevenLabsSettings
    from ..providers.runpod_voice import RunpodVoiceSettings
    character = require(db, Character, character_id)
    preferences = provider_selections(db)
    try:
        settings = configured_voice_settings(character.voice_provider or preferences['voice'], preferences['local_config'])
        content = f'I am {character.name}. This is a preview of my voice.'
        if settings.provider == 'elevenlabs':
            if emotion != 'neutral': raise ValueError('ElevenLabs preview supports neutral delivery only')
            if not 0.7 <= character.speaking_rate <= 1.2: raise ValueError('Invalid ElevenLabs speed')
            pricing = ElevenLabsSettings(model=settings.elevenlabs_model, voice_map=settings.elevenlabs_voice_map,
                micros_per_1000_characters=settings.elevenlabs_micros_per_1000_characters)
            if not resolve_voice_id(character.voice_id, settings.elevenlabs_voice_map): raise ValueError('Voice mapping is unavailable')
        elif settings.provider == 'runpod_voice':
            if not 0.65 <= character.speaking_rate <= 1.5: raise ValueError('Invalid RunPod speed')
            pricing = RunpodVoiceSettings(voice_map=settings.runpod_voice_map,
                micros_per_1000_characters=settings.runpod_micros_per_1000_characters)
            if not resolve_runpod_voice_id(character.voice_id, settings.runpod_voice_map): raise ValueError('Voice mapping is unavailable')
        elif settings.provider == 'openai_realtime':
            from ..providers.openai_realtime_speech import OpenAIRealtimeSettings
            pricing=OpenAIRealtimeSettings(voice_map=settings.openai_realtime_voice_map,max_cost_micros=settings.openai_realtime_max_cost_micros)
            if not resolve_openai_voice_id(character.voice_id,pricing.voice_map) or not 0.65<=character.speaking_rate<=1.5: raise ValueError('Voice mapping or speed is invalid')
        else: raise ValueError('Select a supported paid voice provider')
        amount = pricing.estimate_segment_micros(content)
        monthly_limit = configured_monthly_limit()
    except ValueError as exc:
        raise HTTPException(400, 'Check the paid voice configuration, mapping, speed and monthly budget.') from exc
    binding = {'character_id':character.id, 'revision':character.revision, 'content':content,
        'voice':character.voice_id, 'speed':character.speaking_rate, 'settings':settings.cache_dump(),
        'monthly_limit':monthly_limit, 'estimate_micros':amount}
    if emotion != 'neutral': binding['emotion'] = emotion
    token = hashlib.sha256(json.dumps(binding, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()
    return {'estimate_token':token, 'estimate_micros':amount, 'monthly_limit_micros':monthly_limit,
            'monthly_reserved_micros':monthly_reserved(db)}, (content, character.voice_id, character.speaking_rate, settings)

@app.get('/api/characters/{character_id}/paid-voice-preview/estimate')
def paid_voice_preview_estimate(character_id: int, emotion: Literal['neutral', 'anger', 'fear', 'sadness', 'excitement', 'surprise'] = 'neutral'):
    with Session() as db:
        return paid_preview_quote(db, character_id, emotion)[0]

def paid_preview_result(attempt):
    now=datetime.now(timezone.utc).replace(tzinfo=None)
    recovering=bool(attempt.recovery_until and attempt.recovery_until>now)
    stale_intent=attempt.status=='intent' and attempt.created_at<=now-timedelta(minutes=30)
    return {'token':attempt.token, 'character_id':attempt.character_id, 'status':attempt.status,
            'estimate_micros':attempt.estimate_micros, 'confirmed_micros':attempt.confirmed_micros, 'remote_id':attempt.remote_id,
            'can_resume':bool(attempt.remote_id and attempt.request_snapshot and not recovering and (attempt.status=='uncertain' or stale_intent)),
            'recovery_in_progress':recovering,
            'created_at':attempt.created_at.replace(tzinfo=timezone.utc).isoformat()}

def record_preview_cost(token, metadata):
    """Record only a valid provider-returned charge; estimates remain separate."""
    if not isinstance(metadata,dict) or metadata.get('cost') is None:return
    try: amount=dollars_to_micros(metadata['cost'])
    except ValueError:return
    with Session() as db:
        db.execute(update(PaidVoicePreviewAttempt).where(PaidVoicePreviewAttempt.token==token,
            PaidVoicePreviewAttempt.confirmed_micros.is_(None)).values(confirmed_micros=amount,
            confirmed_at=datetime.now(timezone.utc).replace(tzinfo=None),reviewed_at=None))
        db.commit()

@app.get('/api/characters/{character_id}/paid-voice-previews')
def recent_paid_voice_previews(character_id: int):
    with Session() as db:
        require(db, Character, character_id)
        attempts = db.scalars(select(PaidVoicePreviewAttempt).where(PaidVoicePreviewAttempt.character_id==character_id)
            .order_by(PaidVoicePreviewAttempt.created_at.desc(), PaidVoicePreviewAttempt.token.desc()).limit(20))
        return [paid_preview_result(attempt) for attempt in attempts]

@app.get('/api/paid-voice-previews/{token}')
def paid_voice_preview_status(token: UUID):
    with Session() as db:
        attempt = db.get(PaidVoicePreviewAttempt, str(token))
        if not attempt: raise HTTPException(404, 'Preview request not found')
        return paid_preview_result(attempt)

@app.post('/api/characters/{character_id}/paid-voice-preview')
def create_paid_voice_preview(character_id: int, data: PaidPreviewCreate, idempotency_key: UUID = Header(alias='Idempotency-Key')):
    from ..providers.elevenlabs_voice import ElevenLabsVoiceProvider
    token = str(idempotency_key)
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        existing = db.get(PaidVoicePreviewAttempt, token)
        if existing:
            if existing.character_id != character_id or existing.estimate_token != data.estimate_token:
                raise HTTPException(409, 'This recovery key belongs to a different preview')
            return paid_preview_result(existing)
        now=datetime.now(timezone.utc).replace(tzinfo=None)
        active=db.scalar(select(PaidVoicePreviewAttempt.token).where(PaidVoicePreviewAttempt.character_id==character_id,
            PaidVoicePreviewAttempt.reviewed_at.is_(None),or_(PaidVoicePreviewAttempt.status=='intent',PaidVoicePreviewAttempt.recovery_until>now)).limit(1))
        if active: raise HTTPException(409,'Another preview request for this character may still be running. Check its history and provider status before starting another.')
        if not paid_generation_enabled(): raise HTTPException(403, 'Paid generation is disabled in backend configuration')
        if not data.paid_confirmed: raise HTTPException(400, 'Confirm the paid preview after reviewing its estimate')
        quote, (content, voice, speed, settings) = paid_preview_quote(db, character_id, data.emotion)
        credential = {'runpod_voice':'RUNPOD_API_KEY','elevenlabs':'ELEVENLABS_API_KEY','openai_realtime':'OPENAI_API_KEY'}[settings.provider]
        if not os.environ.get(credential): raise HTTPException(400, 'Configure the selected voice provider credential on the backend')
        if data.estimate_token != quote['estimate_token']: raise HTTPException(409, 'Voice settings changed; review a new estimate')
        if dollars_to_micros(data.max_cost) < quote['estimate_micros']: raise HTTPException(400, 'Preview limit is below the estimate')
        if quote['monthly_reserved_micros'] + quote['estimate_micros'] > quote['monthly_limit_micros']:
            raise HTTPException(400, 'Monthly reservation limit is too low for this preview')
        snapshot=(RunpodPreviewSnapshot(content=content,voice=voice,speed=speed,emotion=data.emotion,
                    voice_map=settings.runpod_voice_map).model_dump_json() if settings.provider=='runpod_voice' else None)
        attempt = PaidVoicePreviewAttempt(token=token, character_id=character_id, estimate_token=quote['estimate_token'],
            estimate_micros=quote['estimate_micros'], status='intent',request_snapshot=snapshot)
        db.add(attempt); db.commit()
    folder = ROOT / 'cache'
    temporary = None
    try:
        if folder.is_symlink(): raise RuntimeError('Preview storage is unavailable')
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / ('paid-preview-' + token + '.wav')
        if target.exists() or target.is_symlink(): raise RuntimeError('Preview storage already exists')
        with tempfile.NamedTemporaryFile(dir=folder, prefix='.paid-preview-', suffix='.wav', delete=False) as handle:
            temporary = Path(handle.name)
        with provider_slot('voice'):
            if settings.provider == 'runpod_voice':
                from ..providers.runpod_voice import RunpodVoiceProvider
                temporary.unlink()
                def submitted(remote_id):
                    with Session() as db:
                        attempt = db.get(PaidVoicePreviewAttempt, token)
                        if not attempt: raise RuntimeError('Preview reservation is unavailable')
                        attempt.remote_id = remote_id; db.commit()
                RunpodVoiceProvider(settings.runpod_voice_map).synthesize(
                    content, voice, temporary, data.emotion, speed, lambda:None,
                    authorize=lambda:True, on_submitted=submitted, on_response=lambda metadata:record_preview_cost(token,metadata))
            elif settings.provider == 'openai_realtime':
                from ..providers.openai_realtime_speech import OpenAIRealtimeVoiceProvider
                temporary.unlink()
                OpenAIRealtimeVoiceProvider(settings.openai_realtime_voice_map,lambda:True).synthesize(
                    content,voice,temporary,data.emotion,speed,lambda:None)
            else:
                ElevenLabsVoiceProvider(settings.elevenlabs_model, settings.elevenlabs_voice_map, lambda:True).synthesize(
                    content, voice, temporary, 'neutral', speed, lambda:None)
        # An atomic hard link cannot overwrite a concurrent file or symlink.
        os.link(temporary, target)
        temporary.unlink(); temporary = None
        with Session() as db:
            attempt=db.get(PaidVoicePreviewAttempt,token); attempt.status='completed'; attempt.reviewed_at=None
            attempt.recovery_owner=None;attempt.recovery_until=None;db.commit()
            return paid_preview_result(attempt)
    except Exception as exc:
        logging.warning('Paid voice preview failed: %s',type(exc).__name__)
        with Session() as db:
            attempt=db.get(PaidVoicePreviewAttempt,token)
            if attempt and attempt.status!='completed' and not (attempt.recovery_until and attempt.recovery_until>datetime.now(timezone.utc).replace(tzinfo=None)):
                attempt.status='uncertain'; attempt.reviewed_at=None; db.commit()
        raise HTTPException(502, 'Preview outcome may be billable; check its recovery status before retrying.') from exc
    finally:
        if temporary: temporary.unlink(missing_ok=True)

@app.post('/api/paid-voice-previews/{token}/resume')
def resume_paid_voice_preview(token: UUID):
    """Retrieve an existing RunPod job without submitting a new generation."""
    from ..providers.runpod_voice import RunpodVoiceProvider, validate_wav, MAX_BYTES
    token=str(token);owner=str(uuid4());now=datetime.now(timezone.utc).replace(tzinfo=None)
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        attempt=require(db,PaidVoicePreviewAttempt,token)
        if attempt.status=='completed': return paid_preview_result(attempt)
        stale_intent=attempt.status=='intent' and attempt.created_at<=now-timedelta(minutes=30)
        if attempt.status!='uncertain' and not stale_intent: raise HTTPException(409,'The original preview request may still be running')
        if attempt.recovery_until and attempt.recovery_until>now: raise HTTPException(409,'Preview retrieval is already in progress')
        if not attempt.remote_id or not attempt.request_snapshot: raise HTTPException(409,'This preview has no recoverable RunPod job and request snapshot')
        if not paid_generation_enabled() or not os.environ.get('RUNPOD_API_KEY'):
            raise HTTPException(403,'Enable paid generation and configure the RunPod credential before retrieving this job')
        try: snapshot=RunpodPreviewSnapshot.model_validate_json(attempt.request_snapshot)
        except ValueError as exc: raise HTTPException(409,'The saved preview request cannot be validated') from exc
        remote_id=attempt.remote_id
        attempt.recovery_owner=owner;attempt.recovery_until=now+timedelta(minutes=30);attempt.reviewed_at=None
        db.commit()
    folder=ROOT/'cache';temporary=None
    def checkpoint():
        with Session() as db:
            current=db.get(PaidVoicePreviewAttempt,token)
            if not current or current.recovery_owner!=owner or not current.recovery_until or current.recovery_until<=datetime.now(timezone.utc).replace(tzinfo=None):
                raise RuntimeError('Preview retrieval lease expired')
    def validate_existing(path):
        if path.is_symlink() or not path.is_file(): raise RuntimeError('Preview storage is unavailable')
        with path.open('rb') as stream: content=stream.read(MAX_BYTES+1)
        if len(content)>MAX_BYTES: raise RuntimeError('Preview audio is too large')
        validate_wav(content)
    try:
        if folder.is_symlink(): raise RuntimeError('Preview storage is unavailable')
        folder.mkdir(parents=True,exist_ok=True)
        target=folder/('paid-preview-'+token+'.wav')
        checkpoint()
        if target.exists() or target.is_symlink(): validate_existing(target)
        else:
            with tempfile.NamedTemporaryFile(dir=folder,prefix='.paid-preview-resume-',suffix='.wav',delete=False) as handle:
                temporary=Path(handle.name)
            temporary.unlink()
            with provider_slot('voice',checkpoint):
                RunpodVoiceProvider(snapshot.voice_map).synthesize(snapshot.content,snapshot.voice,temporary,snapshot.emotion,snapshot.speed,
                    checkpoint,remote_id=remote_id,on_response=lambda metadata:record_preview_cost(token,metadata))
            checkpoint()
            try: os.link(temporary,target)
            except FileExistsError: validate_existing(target)
        checkpoint()
        with Session() as db:
            changed=db.execute(update(PaidVoicePreviewAttempt).where(PaidVoicePreviewAttempt.token==token,
                PaidVoicePreviewAttempt.recovery_owner==owner).values(status='completed',reviewed_at=None,recovery_owner=None,recovery_until=None))
            if not changed.rowcount: db.rollback();raise RuntimeError('Preview retrieval state changed')
            db.commit();attempt=db.get(PaidVoicePreviewAttempt,token);return paid_preview_result(attempt)
    except Exception as exc:
        logging.warning('RunPod preview retrieval failed: %s',type(exc).__name__)
        with Session() as db:
            db.execute(update(PaidVoicePreviewAttempt).where(PaidVoicePreviewAttempt.token==token,
                PaidVoicePreviewAttempt.recovery_owner==owner,PaidVoicePreviewAttempt.status!='completed')
                .values(status='uncertain',reviewed_at=None,recovery_owner=None,recovery_until=None))
            db.commit()
        raise HTTPException(502,'Preview retrieval failed. The existing RunPod job may still be billable; check its status before trying again.') from exc
    finally:
        if temporary: temporary.unlink(missing_ok=True)

@app.get('/api/paid-voice-previews/{token}/audio')
def paid_voice_preview_audio(token: UUID):
    with Session() as db:
        attempt=db.get(PaidVoicePreviewAttempt,str(token))
        if not attempt or attempt.status != 'completed': raise HTTPException(404, 'Completed preview not found')
    folder=ROOT/'cache'; path=folder/('paid-preview-'+str(token)+'.wav')
    if folder.is_symlink() or path.is_symlink() or not path.is_file(): raise HTTPException(404, 'Preview audio is unavailable')
    return FileResponse(path, media_type='audio/wav', filename='voice-preview.wav', content_disposition_type='inline')

@app.get('/api/characters/{character_id}/voice-preview')
def voice_preview(character_id: int, emotion: VoicePreviewEmotion = 'neutral'):
    content, voice, rate, voice_settings, key = voice_preview_configuration(character_id, emotion)
    if voice_settings.provider in ('runpod_voice','openai_realtime'): raise HTTPException(403, 'Use the separately quoted and approved paid voice preview; no provider request was made')
    if voice_settings.provider == 'elevenlabs':
        raise HTTPException(403, 'Use the separately quoted and approved paid voice preview; no provider request was made')
    folder = ROOT / 'cache'; folder.mkdir(exist_ok=True)
    path = folder / (key + '.wav')
    pending = folder / (key + '.preview.pending')
    def check_cache(check):
        try: check()
        except ValueError as exc:
            raise HTTPException(409, 'Voice preview cache is missing or changed; reset the voice preview and press play.') from exc
    try:
        with cross_process_cache_lock(folder/'preview-locks'/key):
            if path.is_symlink(): raise RuntimeError('Invalid preview cache path')
            if not path.exists():
                check_cache(lambda: ensure_missing_cache_may_be_created(path, 'preview'))
                if voice_settings.provider=='local_http' and (pending.exists() or pending.is_symlink()):
                    raise HTTPException(409, 'The previous preview may still have run. Check the local voice service, then reset the preview before trying again.')
                with tempfile.NamedTemporaryFile(dir=folder, suffix='.wav', delete=False) as tmp:
                    temp = Path(tmp.name)
                try:
                    with provider_slot('voice'):
                        if voice_settings.provider == 'system': speech(content, voice, temp, emotion=emotion, speed=rate)
                        else:
                            if voice_settings.provider=='local_http':
                                with pending.open('x',encoding='utf-8') as marker:
                                    marker.write('Submission outcome may be unknown; do not automatically resubmit.\n')
                            def piper_revision():
                                with Session() as db:
                                    return effective_piper_revision(provider_selections(db)['local_config'])
                            provider = voice_provider(voice_settings, piper_revision) if voice_settings.provider == 'piper' else voice_provider(voice_settings)
                            provider.synthesize(content, voice, temp, emotion, rate, lambda: None)
                    temp.replace(path)
                finally: temp.unlink(missing_ok=True)
            check_cache(lambda: ensure_cache_integrity(path, 'preview'))
            if voice_settings.provider=='local_http': pending.unlink(missing_ok=True)
    except HTTPException:
        raise
    except Exception as exc:
        logging.warning('Voice preview failed: %s', type(exc).__name__)
        raise HTTPException(503, 'Voice preview failed; check the voice provider and backend logs.') from exc
    return FileResponse(path, filename='voice-preview.wav', media_type='audio/wav', content_disposition_type='inline')

@app.delete('/api/characters/{character_id}/voice-preview', status_code=204)
def clear_voice_preview(character_id: int, emotion: VoicePreviewEmotion = 'neutral'):
    _, _, _, _, key = voice_preview_configuration(character_id, emotion)
    folder=ROOT/'cache';folder.mkdir(exist_ok=True)
    path=folder/(key+'.wav');sidecar=path.with_name(path.name+'.sha256');pending=folder/(key+'.preview.pending')
    try:
        with cross_process_cache_lock(folder/'preview-locks'/key):
            path.unlink(missing_ok=True)
            sidecar.unlink(missing_ok=True)
            pending.unlink(missing_ok=True)
    except OSError as exc:
        raise HTTPException(500, 'Could not clear the voice preview cache; check storage.') from exc
    from fastapi import Response
    return Response(status_code=204)

@app.get('/api/voices')
def voices(): return VOICES
def generation_image_count(plan, regenerated: set[int] | None = None):
    regenerated = regenerated or set()
    return len({(scene.visual_prompt, scene.reference_item_id) for index, scene in enumerate(plan.scenes)
                if index not in regenerated and scene.image_asset_id is None}) + len(regenerated)

def estimate_for_chapter(db, chapter, preferences=None, regenerated=None):
    if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
    preferences = preferences if preferences is not None else provider_selections(db)
    try:
        settings = configured_image_settings(preferences['image'], preferences['local_config'])
    except ValueError as exc:
        raise HTTPException(400, 'Invalid image configuration; check the selected provider and backend settings.') from exc
    try:
        plan = Plan.model_validate_json(chapter.plan)
        if settings.provider in ('openai', 'runpod') and any(not scene.visual_prompt.strip() or len(scene.visual_prompt) > 8000 for scene in plan.scenes):
            raise ValueError('Paid image prompts must contain 1 to 8000 characters')
        regenerated = set(regenerated or ())
        if any(index < 0 or index >= len(plan.scenes) for index in regenerated):
            raise ValueError('A regenerated scene is not in the saved plan')
        count = generation_image_count(plan, regenerated)
        total = count * settings.price_micros
        voice_quote, voice_binding = paid_voice_quote_for_chapter(db, chapter, plan, preferences)
        paid_required = settings.provider in ('openai', 'runpod') or bool(voice_quote['segments'])
        month_limit = configured_monthly_limit() if paid_required else None
    except ValueError as exc:
        raise HTTPException(400, 'Invalid voice configuration or production plan; check provider settings and saved voice speeds.') from exc
    require_manageable_plan(plan)
    digest = hashlib.sha256((str(chapter.id) + ':' + plan.model_dump_json() + ':' + settings.model_dump_json() + ':' + str(month_limit)).encode()).hexdigest()
    if voice_binding is not None:
        digest = hashlib.sha256((digest + ':voice:' + json.dumps(voice_binding, sort_keys=True, ensure_ascii=True, separators=(',', ':'))).encode()).hexdigest()
    if regenerated:
        digest = hashlib.sha256((digest + ':regenerate:' + ','.join(map(str, sorted(regenerated)))).encode()).hexdigest()
    # Prior unresolved paid exposure remains relevant even while the selected
    # image provider is local and no monthly limit is configured for this job.
    current = monthly_reserved(db)
    return settings, plan, {'provider':settings.provider, 'plan_revision':chapter.plan_revision, 'image_count':count, 'image_unit_micros':settings.price_micros,
        'estimated_max_micros':total, 'monthly_limit_micros':month_limit, 'monthly_reserved_micros':current,
        'paid_required':paid_required, 'voice_estimated_micros':voice_quote['estimated_micros'],
        'voice_segment_count':len(voice_quote['segments']), 'video_estimated_micros':0, 'estimated_paid_total_micros':total + voice_quote['estimated_micros'],
        'category_estimates': {
            'language_model': {'estimated_micros': None, 'status': 'not estimated'},
            'voice': {'estimated_micros': voice_quote['estimated_micros'] if voice_quote['segments'] else None, 'status': 'configured estimate' if voice_quote['segments'] else 'not estimated'},
            'image': {'estimated_micros': total, 'status': 'configured estimate' if settings.price_micros else 'local or mock; external costs not estimated'},
            'video': {'estimated_micros': None, 'status': 'not estimated'},
            'sound': {'estimated_micros': None, 'status': 'not estimated'}},
        'total_estimate_complete': False,
        'confirmed_actual_micros':None, 'estimate_token':digest,
        'note':'Configured image and paid voice estimates do not include every category or infrastructure costs; confirmed charges are unavailable.'}

def include_paid_video_estimate(result, allocation):
    """Bind the approved video allocation into the combined episode quote."""
    if not allocation['allocations']: raise HTTPException(400, 'No RunPod animation fits the selected limits')
    result['video_estimated_micros']=allocation['estimated_cost_micros']
    result['estimated_paid_total_micros']+=allocation['estimated_cost_micros']
    result['paid_required']=True
    result['monthly_limit_micros']=configured_monthly_limit()
    result['estimate_token']=hashlib.sha256((result['estimate_token']+':video:'+allocation['estimate_token']).encode()).hexdigest()
    return result

@app.get('/api/video/capabilities')
def get_video_capabilities():
    with Session() as db: preferences = provider_selections(db)
    return video_capabilities(preferences)

@app.post('/api/chapters/{chapter_id}/animation-estimate')
def animation_estimate(chapter_id: int, data: AnimationEstimateRequest):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
        if chapter.plan_revision != data.expected_plan_revision:
            raise HTTPException(409, 'The plan changed; reload it before estimating animation')
        plan = Plan.model_validate_json(chapter.plan)
        if not set(data.preferred_scene_ids).issubset({scene.timeline_id for scene in plan.scenes}):
            raise HTTPException(400, 'A selected animation scene is not in the saved plan')
        if data.mode != 'economy' and any(scene.parallax_mask_asset_id for scene in plan.scenes):
            raise HTTPException(400, 'Mask-based parallax is available only in Economy mode')
        result = estimate_animation(plan, chapter.id, chapter.plan_revision, data)
        preferences = provider_selections(db)
        try: video_settings = configured_local_video(preferences['video'], preferences['local_config'])
        except ValueError as exc: raise HTTPException(400, 'Invalid local video settings; check the provider configuration.') from exc
        if video_settings and video_settings.provider in ('runpod_hailuo','runway_kling') and data.mode != 'economy':
            if data.price_per_second_micros: raise HTTPException(400, 'Paid clip prices come from backend configuration')
            result=estimate_hailuo(plan,chapter.id,chapter.plan_revision,data.mode,data.max_seconds,data.max_cost_micros,video_settings,data.preferred_scene_ids)
            from ..services.animation_candidates import snapshot_animation_candidates
            snapshot_animation_candidates(db,chapter,plan,json.dumps({'settings':video_settings.model_dump(),'allocations':result['allocations']}))
            result['generation_available']=paid_generation_enabled() and bool(os.environ.get('RUNWAYML_API_SECRET' if video_settings.provider=='runway_kling' else 'RUNPOD_API_KEY'))
            result['note']='Configured paid clip estimates; provider charges and infrastructure can differ. Full mode can use up to 20 clips per scene, conditioning each on a frame near the end of the previous clip; continuity is not guaranteed. The final frame is held when speech runs longer.'
        elif video_settings and data.mode != 'economy':
            result['estimate_token'] = hashlib.sha256((result['estimate_token'] + video_settings.model_dump_json()).encode()).hexdigest()
            result['generation_available'] = True
            result['note'] = 'Local service configured, not verified. Costs entered here are estimates; only a trusted non-billable local service is supported.'
        return result

@app.get('/api/chapters/{chapter_id}/estimate')
def estimate_chapter(chapter_id: int, llm_tokens: int | None = Query(default=None, ge=0, le=10000000),
                     video_seconds: float | None = Query(default=None, ge=0, le=3600, allow_inf_nan=False),
                     sound_seconds: float | None = Query(default=None, ge=0, le=3600, allow_inf_nan=False),
                     regenerate_image_scene_ids: list[UUID] | None = Query(default=None),
                     regenerate_speech_segment_ids: list[UUID] | None = Query(default=None),
                     regenerate_sound_cue_ids: list[UUID] | None = Query(default=None),
                     regenerate_animation_scene_ids: list[UUID] | None = Query(default=None),
                     animation_mode: Literal['economy','cinematic','full']='economy',
                     max_animated_seconds: float = Query(default=0, ge=0, le=3600, allow_inf_nan=False),
                     max_animation_cost_micros: int = Query(default=0, ge=0, le=1000000000000)):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        if regenerate_image_scene_ids and len(regenerate_image_scene_ids) > 100:
            raise HTTPException(400, 'Select at most 100 scenes for image regeneration')
        settings, plan, result = estimate_for_chapter(db, chapter)
        if regenerate_image_scene_ids:
            scene_by_id = {scene.timeline_id: index for index, scene in enumerate(plan.scenes)}
            if any(scene_id not in scene_by_id for scene_id in regenerate_image_scene_ids):
                raise HTTPException(400, 'An image regeneration scene is not in the saved plan')
            regenerated = {scene_by_id[scene_id] for scene_id in regenerate_image_scene_ids}
            settings, plan, result = estimate_for_chapter(db, chapter, regenerated=regenerated)
        allocation = None
        if not set(regenerate_animation_scene_ids or ()).issubset({scene.timeline_id for scene in plan.scenes}):
            raise HTTPException(400, 'A selected regeneration item is not in the saved plan')
        if animation_mode != 'economy':
            preferences=provider_selections(db)
            try: video_settings=configured_local_video(preferences['video'],preferences['local_config'])
            except ValueError as exc: raise HTTPException(400,'Invalid animation provider settings.') from exc
            if video_settings and video_settings.provider in ('runpod_hailuo','runway_kling'):
                allocation=estimate_hailuo(plan,chapter.id,chapter.plan_revision,animation_mode,max_animated_seconds,max_animation_cost_micros,video_settings,regenerate_animation_scene_ids)
                from ..services.animation_candidates import snapshot_animation_candidates
                snapshot_animation_candidates(db,chapter,plan,json.dumps({'settings':video_settings.model_dump(),'allocations':allocation['allocations']}))
                include_paid_video_estimate(result,allocation)
        # This selection subtotal is informational only. The authoritative episode
        # quote remains conservative because cache misses can create more work.
        speech_ids = set(regenerate_speech_segment_ids or ())
        cue_ids = set(regenerate_sound_cue_ids or ())
        animation_ids = set(regenerate_animation_scene_ids or ())
        if len(speech_ids) > 1000 or len(cue_ids) > 1000 or len(animation_ids) > 100:
            raise HTTPException(400, 'Too many selected regeneration items')
        known_speech = {segment.id for scene in plan.scenes for segment in scene.segments}
        known_cues = {cue.id for scene in plan.scenes for cue in scene.sound_cues}
        known_scenes = {scene.timeline_id for scene in plan.scenes}
        if not speech_ids.issubset(known_speech) or not cue_ids.issubset(known_cues) or not animation_ids.issubset(known_scenes):
            raise HTTPException(400, 'A selected regeneration item is not in the saved plan')
        voice_quote, _ = paid_voice_quote_for_chapter(db, chapter, plan, provider_selections(db))
        selected_voice = [entry for entry in voice_quote['segments'] if UUID(entry['segment_id']) in speech_ids]
        from ..services.costing.cache_projection import cache_projection
        selected_image_indices = {index for index, scene in enumerate(plan.scenes) if scene.timeline_id in set(regenerate_image_scene_ids or ())}
        projection = cache_projection(db, chapter, plan, settings, provider_selections(db), voice_quote,
                                      selected_image_indices, speech_ids, ROOT / 'cache')
        projection['estimated_paid_after_verified_cache_micros'] = max(0, result['estimated_paid_total_micros'] - projection['speech_savings_micros'] - projection['image_savings_micros'])
        result['cache_projection'] = projection
        selected_cues = [cue for scene in plan.scenes for cue in scene.sound_cues if cue.id in cue_ids]
        cue_assets = {asset.id: asset for asset in db.scalars(select(SoundAsset).where(SoundAsset.novel_id == chapter.novel_id, SoundAsset.id.in_([cue.asset_id for cue in selected_cues])))} if selected_cues else {}
        procedural_only = bool(selected_cues) and all(cue.asset_id in cue_assets and cue_assets[cue.asset_id].source_type == 'procedural' for cue in selected_cues)
        result['selected_regeneration'] = {
            'image_scenes': len(set(regenerate_image_scene_ids or ())),
            'image_estimated_micros': len(set(regenerate_image_scene_ids or ())) * settings.price_micros,
            'speech_segments': len(speech_ids), 'paid_speech_segments': len(selected_voice),
            'speech_estimated_micros': sum(entry['estimate_micros'] for entry in selected_voice),
            'animation_scenes': len(animation_ids),
            'animation_estimated_micros': sum(item['estimated_cost_micros'] for item in allocation['allocations'] if UUID(item['scene_id']) in animation_ids) if allocation is not None and animation_ids.issubset({UUID(item['scene_id']) for item in allocation['allocations']}) else None,
            'sound_cues': len(cue_ids), 'sound_estimated_micros': 0 if procedural_only else None,
            'note': 'Selected subtotals exclude unpriced sound and other dependencies. The episode authorization estimate remains conservative.'}
        planned=planning_estimate(rates_for(db),plan,result['image_count'],llm_tokens=llm_tokens,
                                  video_seconds=video_seconds,sound_seconds=sound_seconds)
        image=planned['category_estimates']['image']
        if image['estimated_micros'] is None and settings.price_micros:
            image.update(estimated_micros=result['estimated_max_micros'],status='configured image provider estimate')
        voice=planned['category_estimates']['voice']
        if voice['estimated_micros'] is None and result['voice_segment_count']:
            voice.update(estimated_micros=result['voice_estimated_micros'],status='configured paid voice estimate')
        video=planned['category_estimates']['video']
        if video['estimated_micros'] is None and result['video_estimated_micros']:
            video.update(estimated_micros=result['video_estimated_micros'],status='configured paid video estimate')
        known=[item['estimated_micros'] for item in planned['category_estimates'].values() if item['estimated_micros'] is not None]
        planned['partial_planning_total_micros']=sum(known)
        planned['total_estimate_complete']=len(known)==len(planned['category_estimates'])
        result.update(planned)
        result['note']='This is not a complete episode total unless all rates and quantities are supplied. Planning estimates exclude infrastructure and are not confirmed charges or spending limits.'
        return result

@app.get('/api/usage')
def usage():
    with Session() as db:
        linked_reviewed=select(ProviderAttempt.id).where(ProviderAttempt.legacy_reservation_id==UsageReservation.id,
            or_(ProviderAttempt.reviewed_at.is_not(None),ProviderAttempt.confirmed_micros.is_not(None))).exists()
        reservation_order=case((and_(UsageReservation.reviewed_at.is_(None),~linked_reviewed),0),else_=1)
        attempt_order=case((and_(ProviderAttempt.reviewed_at.is_(None),ProviderAttempt.confirmed_micros.is_(None)),0),else_=1)
        # Show oldest unresolved items first, so large libraries can review
        # successive batches instead of permanently hiding older exposure.
        rows = list(db.scalars(select(UsageReservation).order_by(reservation_order,UsageReservation.id.asc()).limit(100)))
        attempts = list(db.scalars(select(ProviderAttempt).order_by(attempt_order,ProviderAttempt.id.asc()).limit(100)))
        preview_order=case((and_(PaidVoicePreviewAttempt.reviewed_at.is_(None),PaidVoicePreviewAttempt.confirmed_micros.is_(None)),0),else_=1)
        previews = list(db.scalars(select(PaidVoicePreviewAttempt).order_by(preview_order,PaidVoicePreviewAttempt.created_at.asc()).limit(100)))
        directors = list(db.scalars(select(PaidDirectorAttempt).order_by(PaidDirectorAttempt.reviewed_at.is_not(None),PaidDirectorAttempt.created_at.asc()).limit(100)))
        sounds = list(db.scalars(select(PaidSoundAttempt).order_by(PaidSoundAttempt.reviewed_at.is_not(None),PaidSoundAttempt.created_at.asc()).limit(100)))
        references = list(db.execute(select(PaidReferenceAttempt,ReferenceGenerationJob.status).join(ReferenceGenerationJob,ReferenceGenerationJob.id==PaidReferenceAttempt.job_id).order_by(PaidReferenceAttempt.reviewed_at.is_not(None),PaidReferenceAttempt.created_at.asc()).limit(100)))
        animations = list(db.scalars(select(PaidAnimationCandidateAttempt).order_by(PaidAnimationCandidateAttempt.reviewed_at.is_not(None),PaidAnimationCandidateAttempt.created_at.asc()).limit(100)))
        candidates = list(db.scalars(select(PaidSceneCandidateAttempt).order_by(PaidSceneCandidateAttempt.reviewed_at.is_not(None),PaidSceneCandidateAttempt.created_at.asc()).limit(100)))
        clones = list(db.scalars(select(VoiceCloneAttempt).order_by(VoiceCloneAttempt.reviewed_at.is_not(None),VoiceCloneAttempt.created_at.asc()).limit(100)))
        linked_rows = dict(db.execute(select(ProviderAttempt.legacy_reservation_id,ProviderAttempt.id).where(
            ProviderAttempt.legacy_reservation_id.in_([row.id for row in rows]))).all()) if rows else {}
        start=month_start()
        known=int(db.scalar(select(func.coalesce(func.sum(ProviderAttempt.confirmed_micros),0)).where(ProviderAttempt.created_at>=start,ProviderAttempt.confirmed_micros.is_not(None))) or 0)
        lifetime_known=int(db.scalar(select(func.coalesce(func.sum(ProviderAttempt.confirmed_micros),0)).where(ProviderAttempt.confirmed_micros.is_not(None))) or 0)
        known+=int(db.scalar(select(func.coalesce(func.sum(PaidVoicePreviewAttempt.confirmed_micros),0)).where(PaidVoicePreviewAttempt.created_at>=start,PaidVoicePreviewAttempt.confirmed_micros.is_not(None))) or 0)
        lifetime_known+=int(db.scalar(select(func.coalesce(func.sum(PaidVoicePreviewAttempt.confirmed_micros),0)).where(PaidVoicePreviewAttempt.confirmed_micros.is_not(None))) or 0)
        known+=int(db.scalar(select(func.coalesce(func.sum(PaidAnimationCandidateAttempt.confirmed_micros),0)).where(PaidAnimationCandidateAttempt.created_at>=start,PaidAnimationCandidateAttempt.confirmed_micros.is_not(None))) or 0)
        lifetime_known+=int(db.scalar(select(func.coalesce(func.sum(PaidAnimationCandidateAttempt.confirmed_micros),0)).where(PaidAnimationCandidateAttempt.confirmed_micros.is_not(None))) or 0)
        # Unresolved exposure carries across month boundaries; count it as
        # outstanding even when the submission originated in a previous month.
        unknown=int(db.scalar(select(func.count()).select_from(ProviderAttempt).where(ProviderAttempt.confirmed_micros.is_(None))) or 0)
        linked=select(ProviderAttempt.legacy_reservation_id).where(ProviderAttempt.legacy_reservation_id.is_not(None))
        unknown+=int(db.scalar(select(func.count()).select_from(UsageReservation).where(UsageReservation.id.not_in(linked))) or 0)
        unknown+=int(db.scalar(select(func.count()).select_from(PaidVoicePreviewAttempt).where(PaidVoicePreviewAttempt.confirmed_micros.is_(None))) or 0)
        unknown+=int(db.scalar(select(func.count()).select_from(PaidDirectorAttempt)) or 0)
        unknown+=int(db.scalar(select(func.count()).select_from(PaidSoundAttempt)) or 0)
        unknown+=int(db.scalar(select(func.count()).select_from(PaidReferenceAttempt)) or 0)
        unknown+=int(db.scalar(select(func.count()).select_from(VoiceCloneAttempt)) or 0)
        unknown+=int(db.scalar(select(func.count()).select_from(PaidSceneCandidateAttempt)) or 0)
        unknown+=int(db.scalar(select(func.count()).select_from(PaidAnimationCandidateAttempt).where(PaidAnimationCandidateAttempt.confirmed_micros.is_(None))) or 0)
        estimated=int(db.scalar(select(func.coalesce(func.sum(ProviderAttempt.estimate_micros),0)).where(ProviderAttempt.created_at>=start)) or 0)
        estimated+=int(db.scalar(select(func.coalesce(func.sum(UsageReservation.amount_micros),0)).where(UsageReservation.created_at>=start,UsageReservation.id.not_in(linked))) or 0)
        estimated+=int(db.scalar(select(func.coalesce(func.sum(PaidVoicePreviewAttempt.estimate_micros),0)).where(PaidVoicePreviewAttempt.created_at>=start)) or 0)
        estimated+=int(db.scalar(select(func.coalesce(func.sum(PaidDirectorAttempt.estimate_micros),0)).where(PaidDirectorAttempt.created_at>=start)) or 0)
        estimated+=int(db.scalar(select(func.coalesce(func.sum(PaidSoundAttempt.estimate_micros),0)).where(PaidSoundAttempt.created_at>=start)) or 0)
        estimated+=int(db.scalar(select(func.coalesce(func.sum(PaidReferenceAttempt.estimate_micros),0)).where(PaidReferenceAttempt.created_at>=start)) or 0)
        estimated+=int(db.scalar(select(func.coalesce(func.sum(VoiceCloneAttempt.estimate_micros),0)).where(VoiceCloneAttempt.created_at>=start)) or 0)
        estimated+=int(db.scalar(select(func.coalesce(func.sum(PaidSceneCandidateAttempt.estimate_micros),0)).where(PaidSceneCandidateAttempt.created_at>=start)) or 0)
        estimated+=int(db.scalar(select(func.coalesce(func.sum(PaidAnimationCandidateAttempt.estimate_micros),0)).where(PaidAnimationCandidateAttempt.created_at>=start)) or 0)
        return {'monthly_reserved_micros': monthly_reserved(db), 'monthly_estimated_micros':estimated,
                'monthly_known_confirmed_micros':known, 'monthly_unknown_charge_count':unknown,
                'lifetime_known_confirmed_micros':lifetime_known,
                'confirmed_actual_micros': None, 'reservations': [{**obj(row),'linked_attempt_id':linked_rows.get(row.id)} for row in rows],
                'attempts': [{'id':a.id,'job_id':a.job_id,'provider':a.provider,'category':a.category,'status':a.status,'reviewed_at':a.reviewed_at,
                              'estimate_micros':a.estimate_micros,'reserved_micros':a.reserved_micros,
                              'confirmed_micros':a.confirmed_micros,'evidence_kind':a.evidence_kind,'created_at':a.created_at}
                             for a in attempts],
                'standalone_attempts': [*({'kind':'voice_preview','id':a.token,'status':a.status,'estimate_micros':a.estimate_micros,'confirmed_micros':a.confirmed_micros,'reviewed_at':a.reviewed_at} for a in previews),
                                        *({'kind':'director','id':a.token,'status':a.status,'estimate_micros':a.estimate_micros,'reviewed_at':a.reviewed_at} for a in directors),
                                        *({'kind':'sound','id':a.token,'status':a.status,'estimate_micros':a.estimate_micros,'reviewed_at':a.reviewed_at} for a in sounds),
                                        *({'kind':'reference','id':str(a.job_id),'status':status,'estimate_micros':a.estimate_micros,'reviewed_at':a.reviewed_at,'remote_id':a.remote_id} for a,status in references),
                                        *({'kind':'voice_clone','id':a.token,'status':a.status,'estimate_micros':a.estimate_micros,'reviewed_at':a.reviewed_at} for a in clones),
                                        *({'kind':'scene_candidate','id':a.token,'status':a.status,'estimate_micros':a.estimate_micros,'reviewed_at':a.reviewed_at,'remote_id':a.remote_id} for a in candidates),
                                        *({'kind':'animation_candidate','id':a.token,'status':a.status,'estimate_micros':a.estimate_micros,'reviewed_at':a.reviewed_at,'confirmed_micros':a.confirmed_micros,'remote_id':a.remote_id} for a in animations)]}

class ExposureReview(BaseModel):
    checked_provider: Literal[True]

@app.post('/api/usage/exposure/{kind}/{identifier}/review')
def review_exposure(kind: Literal['attempt','reservation','voice_preview','director','sound','reference','scene_candidate','animation_candidate'], identifier: str, data: ExposureReview):
    """Acknowledge a checked estimate without claiming a provider-confirmed charge."""
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        if kind in ('attempt','reservation'):
            if not identifier.isascii() or not identifier.isdigit() or len(identifier)>19 or int(identifier)>9223372036854775807: raise HTTPException(404,'Exposure not found')
            record=require(db,ProviderAttempt if kind=='attempt' else UsageReservation,int(identifier))
            if kind=='reservation' and db.scalar(select(ProviderAttempt.id).where(ProviderAttempt.legacy_reservation_id==record.id)):
                raise HTTPException(409,'Review the associated provider attempt instead')
            if kind=='attempt' and record.confirmed_micros is not None: raise HTTPException(409,'This attempt already has a confirmed charge')
            job=require(db,Job,record.job_id)
            if job.status in ('queued','running','scheduled','paused'):
                raise HTTPException(409,'Wait until the associated job is inactive before reviewing its exposure')
        elif kind=='reference':
            if not identifier.isascii() or not identifier.isdigit() or len(identifier)>19 or int(identifier)>9223372036854775807: raise HTTPException(404,'Exposure not found')
            record=require(db,PaidReferenceAttempt,int(identifier))
            job=require(db,ReferenceGenerationJob,int(identifier))
            if job.status in ('queued','running','finalizing'): raise HTTPException(409,'Wait until the reference job is inactive before reviewing its exposure')
        else:
            try: key=str(UUID(identifier))
            except ValueError as exc: raise HTTPException(404,'Exposure not found') from exc
            model={'voice_preview':PaidVoicePreviewAttempt,'director':PaidDirectorAttempt,'sound':PaidSoundAttempt,'scene_candidate':PaidSceneCandidateAttempt,'animation_candidate':PaidAnimationCandidateAttempt}[kind]
            record=require(db,model,key)
            if kind=='voice_preview' and record.confirmed_micros is not None: raise HTTPException(409,'This preview already has a provider-reported charge')
            if kind=='voice_preview' and record.recovery_until and record.recovery_until>datetime.now(timezone.utc).replace(tzinfo=None):
                raise HTTPException(409,'Wait until preview retrieval is inactive before reviewing its exposure')
            if kind=='animation_candidate' and record.confirmed_micros is not None:raise HTTPException(409,'This candidate already has a provider-reported charge')
            if kind in ('scene_candidate','animation_candidate') and record.recovery_until and record.recovery_until>datetime.now(timezone.utc).replace(tzinfo=None):
                raise HTTPException(409,'Wait until candidate retrieval is inactive before reviewing its exposure')
            if record.status in ('intent','submitted') and record.created_at > datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(hours=24):
                raise HTTPException(409,'This request may still be running. Check again later before reviewing it.')
        if record.reviewed_at is None:
            record.reviewed_at=datetime.now(timezone.utc).replace(tzinfo=None);db.commit()
        return {'reviewed_at':record.reviewed_at,'confirmed_charge':False,
                'note':'Prior-month exposure is no longer reserved; the actual charge remains unknown.'}

@app.get('/api/cost-capabilities')
def cost_capabilities():
    """Report opt-in without representing estimates as invoice guarantees."""
    enabled = paid_generation_enabled()
    return {'paid_enabled':enabled, 'providers':[
        {'id':'openai','status':'opted in' if enabled else 'disabled','reason':'Provider spend-limit enforcement can lag; invoices may exceed estimates.', 'source':'https://developers.openai.com/api/docs/guides/spend-limits'},
        {'id':'runpod','status':'opted in' if enabled else 'disabled','reason':'Startup, idle time and storage may be billed outside estimates.', 'source':'https://docs.runpod.io/serverless/pricing'},
        {'id':'elevenlabs','status':'opted in' if enabled else 'disabled','reason':'Character credits, plans and actual charges may differ from the configured estimate.', 'source':'https://elevenlabs.io/pricing'}],
        'confirmed_costs':'Only trusted provider receipts or invoices can confirm a charge; estimates and reservations are not confirmed costs.'}

@app.get('/api/pricing/planning-rates')
def get_planning_rates():
    with Session() as db:
        row = db.get(PlanningRates, 1)
        return {**rates_for(db).model_dump(mode='json', exclude={'expected_revision'}), 'revision': row.revision if row else 0}

@app.put('/api/pricing/planning-rates')
def put_planning_rates(data: PlanningRatesWrite):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        row=db.get(PlanningRates,1)
        if data.expected_revision is not None and data.expected_revision != (row.revision if row else 0):
            raise HTTPException(409, 'Planning rates changed in another session; reload before saving')
        if not row: row=PlanningRates(id=1);db.add(row)
        row.rates_json=data.model_dump_json(exclude={'expected_revision'});row.revision=(row.revision or 0)+1;db.commit()
        return {**data.model_dump(mode='json', exclude={'expected_revision'}), 'revision': row.revision}

def prepare_job(db, chapter: Chapter, data: JobCreate, preferences=None):
    preferences = preferences if preferences is not None else provider_selections(db)
    if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
    scheduled_at = data.scheduled_at.astimezone(timezone.utc).replace(tzinfo=None) if data.scheduled_at else None
    if scheduled_at and scheduled_at <= datetime.now(timezone.utc).replace(tzinfo=None):
        raise HTTPException(400, 'Scheduled time must be in the future')
    approval_expires_at = data.approval_expires_at.astimezone(timezone.utc).replace(tzinfo=None) if data.approval_expires_at else None
    if approval_expires_at and approval_expires_at <= datetime.now(timezone.utc).replace(tzinfo=None):
        raise HTTPException(400, 'Approval expiration must be in the future')
    if approval_expires_at and scheduled_at and approval_expires_at <= scheduled_at:
        raise HTTPException(400, 'Approval must expire after the scheduled time')
    if data.animation_mode != 'economy' and chapter.plan:
        try: has_parallax = any(scene.parallax_mask_asset_id for scene in Plan.model_validate_json(chapter.plan).scenes)
        except ValueError as exc: raise HTTPException(400, 'The saved production plan is invalid; review it before queueing.') from exc
        if has_parallax: raise HTTPException(400, 'Mask-based parallax is available only in Economy mode')
    animation_snapshot = None
    known_animation_scenes={scene.timeline_id for scene in Plan.model_validate_json(chapter.plan).scenes}
    if not set(data.regenerate_animation_scene_ids).issubset(known_animation_scenes):
        raise HTTPException(400, 'A selected animation scene has no approved allocation; adjust the animation priorities or limits')
    if data.animation_mode != 'economy':
        try: video_settings = configured_local_video(preferences['video'], preferences['local_config'])
        except ValueError as exc: raise HTTPException(400, 'Invalid local video settings; check the provider configuration.') from exc
        if not video_settings: raise HTTPException(403, 'Generative animation is unavailable; configure a local animation service or select Economy mode')
        if data.expected_plan_revision is None: raise HTTPException(400, 'An animation job requires a saved plan revision')
        if video_settings.provider in ('runpod_hailuo','runway_kling'):
            if not os.environ.get('RUNWAYML_API_SECRET' if video_settings.provider=='runway_kling' else 'RUNPOD_API_KEY'): raise HTTPException(400, 'Configure the selected video provider credential on the backend')
            if data.resolution == 'preview': raise HTTPException(400, 'Preview resolution does not use paid animation; select Economy or a final resolution')
            allocation=estimate_hailuo(Plan.model_validate_json(chapter.plan),chapter.id,chapter.plan_revision,data.animation_mode,
                data.max_animated_seconds,data.max_animation_cost_micros,video_settings,data.regenerate_animation_scene_ids)
            token=allocation['estimate_token']
        else:
            request = AnimationEstimateRequest(mode=data.animation_mode, max_seconds=data.max_animated_seconds, expected_plan_revision=data.expected_plan_revision, preferred_scene_ids=data.regenerate_animation_scene_ids)
            allocation = estimate_animation(Plan.model_validate_json(chapter.plan), chapter.id, chapter.plan_revision, request)
            token = hashlib.sha256((allocation['estimate_token'] + video_settings.model_dump_json()).encode()).hexdigest()
        # Accept an older allocation token only when it already covers every
        # selected scene. Existing queued jobs retain their original snapshots.
        if data.regenerate_animation_scene_ids and data.animation_estimate_token != token:
            old_plan=Plan.model_validate_json(chapter.plan)
            if video_settings.provider in ('runpod_hailuo','runway_kling'):
                legacy=estimate_hailuo(old_plan,chapter.id,chapter.plan_revision,data.animation_mode,data.max_animated_seconds,data.max_animation_cost_micros,video_settings)
                legacy_token=legacy['estimate_token']
            else:
                legacy_request=AnimationEstimateRequest(mode=data.animation_mode,max_seconds=data.max_animated_seconds,expected_plan_revision=data.expected_plan_revision)
                legacy=estimate_animation(old_plan,chapter.id,chapter.plan_revision,legacy_request)
                legacy_token=hashlib.sha256((legacy['estimate_token'] + video_settings.model_dump_json()).encode()).hexdigest()
            if data.animation_estimate_token == legacy_token:
                allocation,token=legacy,legacy_token
        if data.expected_plan_revision != chapter.plan_revision or data.animation_estimate_token != token:
            raise HTTPException(409, 'Review and approve the current local animation allocation before generation')
        if not allocation['allocations']: raise HTTPException(400, 'No animation was allocated under the approved limit')
        allocated_ids = {str(item['scene_id']) for item in allocation['allocations']}
        if any(str(item) not in allocated_ids for item in data.regenerate_animation_scene_ids):
            raise HTTPException(400, 'A selected animation scene has no approved allocation; adjust the animation priorities or limits')
        animation_snapshot = json.dumps({'settings':video_settings.model_dump(), 'mode':data.animation_mode, 'allocations':allocation['allocations'],
            'regenerate_scene_ids':[str(item) for item in data.regenerate_animation_scene_ids]})
    elif data.regenerate_animation_scene_ids:
        raise HTTPException(400, 'Choose and approve an animation allocation before regenerating a scene')
    if any(scene.animation_candidate_id is not None and scene.timeline_id in data.regenerate_animation_scene_ids for scene in Plan.model_validate_json(chapter.plan).scenes):
        raise HTTPException(400,'Remove the approved candidate before requesting a fresh animation for that scene')
    from ..services.animation_candidates import snapshot_animation_candidates
    animation_snapshot=snapshot_animation_candidates(db,chapter,Plan.model_validate_json(chapter.plan),animation_snapshot)
    if data.lip_sync:
        if not data.lip_sync_authorized: raise HTTPException(400, 'Confirm authorization for the synthetic voices and visual assets before using lip sync')
        if not animation_snapshot: raise HTTPException(400, 'Lip sync requires an approved local animation allocation')
        try: lip_settings = configured_lip_sync(preferences['lip_sync'], preferences['local_config'])
        except ValueError as exc: raise HTTPException(400, 'Invalid local lip-sync settings; check the provider configuration.') from exc
        if not lip_settings: raise HTTPException(403, 'Lip synchronization is unavailable')
        snapshot = json.loads(animation_snapshot)
        snapshot['lip_sync'] = {'settings':lip_settings.model_dump(), 'authorized_by_user':True}
        animation_snapshot = json.dumps(snapshot)
    if data.expected_plan_revision is not None and data.expected_plan_revision != chapter.plan_revision:
        raise HTTPException(409, 'The plan changed before the job was queued; reload and review it')
    if db.scalar(select(Job).where(Job.chapter_id == chapter.id, Job.status.in_(['queued','running']))): raise HTTPException(409, 'A job is already active for this chapter')
    settings, plan, estimate = estimate_for_chapter(db, chapter, preferences)
    try: voice_settings = configured_voice_settings(preferences['voice'], preferences['local_config'])
    except ValueError as exc: raise HTTPException(400, 'Invalid voice configuration; check the selected provider and local voice settings.') from exc
    for index, scene in enumerate(plan.scenes):
        incoming = plan.scenes[index - 1].overlap_to_next if index else 0
        if incoming and (scene.segments[0].start_offset or 0) < incoming:
            raise HTTPException(400, f'Scene {index + 1} needs at least {incoming:g}s leading silence before speech for its transition')
        if scene.target_duration is not None and incoming + scene.overlap_to_next >= scene.target_duration:
            raise HTTPException(400, f'Scene {index + 1} target duration is too short for its transitions')
    regenerated = set(data.regenerate_images)
    scene_by_id = {scene.timeline_id: index for index, scene in enumerate(plan.scenes)}
    if any(scene_id not in scene_by_id for scene_id in data.regenerate_image_scene_ids):
        raise HTTPException(400, 'An image regeneration scene is not in the saved plan')
    regenerated.update(scene_by_id[scene_id] for scene_id in data.regenerate_image_scene_ids)
    if any(selection.scene >= len(plan.scenes) or selection.segment >= len(plan.scenes[selection.scene].segments) for selection in data.regenerate_speech):
        raise HTTPException(400, 'A speech regeneration selection is outside the saved plan')
    by_id = {segment.id: (si, index) for si, scene in enumerate(plan.scenes) for index, segment in enumerate(scene.segments)}
    if any(item_id not in by_id for item_id in data.regenerate_speech_ids):
        raise HTTPException(400, 'A speech regeneration item is not in the saved plan')
    selected = {(selection.scene, selection.segment) for selection in data.regenerate_speech}
    selected.update(by_id[item_id] for item_id in data.regenerate_speech_ids)
    speech_snapshot = [{'scene':si, 'segment':index, 'item_id':str(plan.scenes[si].segments[index].id)} for si, index in sorted(selected)]
    if any(index < 0 or index >= len(plan.scenes) for index in regenerated):
        raise HTTPException(400, 'An image regeneration selection is outside the saved plan')
    if any(plan.scenes[index].parallax_mask_asset_id is not None for index in regenerated):
        raise HTTPException(400, 'Remove the parallax mask before regenerating its source illustration')
    if estimate['paid_required'] and regenerated:
        settings, plan, estimate = estimate_for_chapter(db, chapter, preferences, regenerated)
    elif regenerated and animation_snapshot and video_settings.provider in ('runpod_hailuo','runway_kling'):
        settings, plan, estimate = estimate_for_chapter(db, chapter, preferences, regenerated)
    if animation_snapshot and video_settings.provider in ('runpod_hailuo','runway_kling'):
        include_paid_video_estimate(estimate,allocation)
    # Fresh variations have job-specific seeds and cannot be cached before the job exists.
    # For ordinary images, count only cache misses; the worker reserves each actual
    # attempt again, so deleting a cache entry after queueing cannot bypass the limit.
    references = snapshot_references(db, chapter, plan, settings, regenerated)
    uncached = {settings.cache_key(scene.visual_prompt, (str(references[str(scene.timeline_id)]['reference_id']) + ':' + references[str(scene.timeline_id)]['sha256']) if str(scene.timeline_id) in references else None)
                for index, scene in enumerate(plan.scenes)
                if index not in regenerated and scene.image_asset_id is None
                and not (ROOT / 'cache' / (settings.cache_key(scene.visual_prompt, (str(references[str(scene.timeline_id)]['reference_id']) + ':' + references[str(scene.timeline_id)]['sha256']) if str(scene.timeline_id) in references else None) + '.png')).is_file()}
    image_count = len(uncached) + len(regenerated)
    if image_count > data.max_images:
        raise HTTPException(400, f'Plan requires up to {image_count} uncached image attempts; the approved limit is {data.max_images}')
    budget = dollars_to_micros(data.max_cost)
    if estimate['paid_required']:
        if not paid_generation_enabled():
            raise HTTPException(403, 'Paid generation is disabled; enable it explicitly in backend configuration')
        if not data.paid_confirmed:
            raise HTTPException(400, 'Confirm paid generation and review the estimate before starting')
        if data.approved_estimate_token != estimate['estimate_token']:
            raise HTTPException(400, 'Review and approve the current cost estimate before starting paid generation')
        if budget < estimate['estimated_paid_total_micros']:
            raise HTTPException(400, 'Episode limit is below the configured maximum estimate')
        if estimate['estimated_paid_total_micros'] > 0 and estimate['monthly_reserved_micros'] + estimate['estimated_paid_total_micros'] > estimate['monthly_limit_micros']:
            raise HTTPException(400, 'Configured monthly reservation limit is too low for this estimate')
    elif budget != 0:
        raise HTTPException(400, 'Paid budgets are only supported when a paid provider is configured')
    novel = require(db, Novel, chapter.novel_id)
    cue_ids = {cue.asset_id for scene in plan.scenes for cue in [*scene.sound_cues, *scene.music_clips]}
    sounds = list(db.scalars(select(SoundAsset).where(SoundAsset.novel_id == novel.id, SoundAsset.id.in_(cue_ids)))) if cue_ids else []
    if {sound.id for sound in sounds} != cue_ids:
        raise HTTPException(400, 'A sound cue references an unavailable sound in this novel')
    sound_snapshot = {str(sound.id): sound.path for sound in sounds}
    sound_metadata_snapshot = {str(sound.id): {'name': sound.name, 'source_type': sound.source_type,
        'creator': sound.creator, 'source_description': sound.source_description,
        'license_description': sound.license_description, 'attribution': sound.attribution} for sound in sounds}
    sounds_by_id = {sound.id: sound for sound in sounds}
    cues_by_id = {cue.id: cue for scene in plan.scenes for cue in scene.sound_cues}
    regenerated_sounds = {}
    for cue_id in data.regenerate_sound_ids:
        cue = cues_by_id.get(cue_id)
        if not cue: raise HTTPException(400, 'A selected sound cue is not in the saved plan')
        sound = sounds_by_id[cue.asset_id]
        if sound.source_type not in ('procedural','local_http') or not sound.generation_json:
            raise HTTPException(400, 'Only procedural or configured local-service sounds can be regenerated')
        try:
            recipe = json.loads(sound.generation_json)
            if sound.source_type == 'local_http':
                validated_local = LocalSoundRecipe.model_validate(recipe)
                # Explicit configuration authorizes the endpoint; changing it requires a new source sound.
                configured = configured_recipe(validated_local.prompt, validated_local.duration, validated_local.seed, preferences['local_config'])
                if configured.url != validated_local.url or configured.model_revision != validated_local.model_revision:
                    raise ValueError('The saved local sound provider no longer matches the configured service')
                regenerated_sounds[str(cue_id)] = validated_local.model_dump()
            else:
                if recipe.get('algorithm') not in ('procedural-v1', 'procedural-v2'): raise ValueError('Unsupported algorithm')
                validated = SyntheticSoundCreate(name='Sound', kind=recipe['kind'], duration=recipe['duration'], seed=recipe['seed'])
                regenerated_sounds[str(cue_id)] = {**validated.model_dump(exclude={'name'}), 'algorithm':'procedural-v2'}
        except (KeyError, TypeError, ValueError, RuntimeError) as exc:
            raise HTTPException(400, 'The selected sound has invalid or unavailable generation settings; check its provider configuration.') from exc
    image_ids = {scene.image_asset_id for index, scene in enumerate(plan.scenes) if scene.image_asset_id is not None and index not in regenerated} | {scene.parallax_mask_asset_id for scene in plan.scenes if scene.parallax_mask_asset_id is not None} | {cut.image_asset_id for scene in plan.scenes for cut in scene.visual_cuts}
    images = list(db.scalars(select(ImageAsset).where(ImageAsset.novel_id == novel.id, ImageAsset.id.in_(image_ids)))) if image_ids else []
    if {image.id for image in images} != image_ids:
        raise HTTPException(400, 'A scene references an unavailable illustration in this novel')
    image_assets_snapshot = {str(image.id): image.path for image in images}
    try: image_hashes_snapshot = snapshot_image_hashes(ROOT, image_assets_snapshot)
    except ValueError as exc: raise HTTPException(400, str(exc)) from exc
    try:
        audio_paths = used_audio_paths(plan, sound_snapshot, regenerated_sounds, plan.music_source, novel.music_path)
        audio_hashes_snapshot = snapshot_audio_hashes(ROOT, audio_paths)
    except ValueError as exc: raise HTTPException(400, str(exc)) from exc
    for scene in plan.scenes:
        if scene.parallax_mask_asset_id is not None:
            source = (ROOT / image_assets_snapshot[str(scene.image_asset_id)]).resolve()
            mask = (ROOT / image_assets_snapshot[str(scene.parallax_mask_asset_id)]).resolve()
            if not source.is_relative_to(ROOT.resolve()) or not mask.is_relative_to(ROOT.resolve()):
                raise HTTPException(400, 'The parallax illustration or mask is unavailable')
            try: validate_parallax_dimensions(source, mask)
            except ValueError as exc: raise HTTPException(400, str(exc)) from exc
    characters = list(db.scalars(select(Character).where(Character.novel_id == chapter.novel_id)))
    voices = {c.name: c.voice_id for c in characters}
    rates = {c.name: c.speaking_rate for c in characters}
    speakers = {segment.speaker for scene in plan.scenes for segment in scene.segments}
    try:
        overrides = {}
        provider_configs = {voice_settings.provider: voice_settings.model_dump(mode='json')}
        for c in characters:
            if c.name in speakers and c.voice_id.startswith(DIRECT_PREFIX) and (c.voice_provider or voice_settings.provider) != 'elevenlabs':
                raise HTTPException(400, f'{c.name} uses an ElevenLabs voice ID; select ElevenLabs or choose a shared voice slot')
            if c.name in speakers and c.voice_id.startswith(RUNPOD_VOICE_PREFIX) and (c.voice_provider or voice_settings.provider) != 'runpod_voice':
                raise HTTPException(400, f'{c.name} uses a RunPod voice ID; select RunPod or choose a shared voice slot')
            if c.name in speakers and c.voice_id.startswith(OPENAI_VOICE_PREFIX) and (c.voice_provider or voice_settings.provider) != 'openai_realtime':
                raise HTTPException(400, f'{c.name} uses an OpenAI voice ID; select OpenAI or choose a shared voice slot')
            if not c.voice_provider or c.name not in speakers or c.name == 'Narrator': continue
            if c.voice_provider not in provider_configs:
                provider_configs[c.voice_provider] = configured_voice_settings(c.voice_provider, preferences['local_config']).model_dump(mode='json')
            overrides[c.name] = provider_configs[c.voice_provider]
    except ValueError as exc:
        raise HTTPException(400, 'A speaking character has invalid voice-provider configuration; check character and local voice settings.') from exc
    job = Job(chapter_id=chapter.id, scheduled_at=scheduled_at, approval_expires_at=approval_expires_at, status='scheduled' if scheduled_at else 'queued', stage='Scheduled' if scheduled_at else 'queued', plan_snapshot=plan.model_dump_json(), plan_revision_snapshot=chapter.plan_revision, approved_estimate_token=data.approved_estimate_token, voices_snapshot=json.dumps(voices),
              voice_rates_snapshot=json.dumps(rates), voice_config=voice_settings.model_dump_json(), voice_overrides_snapshot=json.dumps(overrides), animation_snapshot=animation_snapshot,
              image_config=settings.model_dump_json(), max_images=data.max_images,
              regenerate_images=json.dumps(sorted(regenerated)),
              regenerate_speech=json.dumps(speech_snapshot),
              sound_snapshot=json.dumps(sound_snapshot),
              sound_metadata_snapshot=json.dumps(sound_metadata_snapshot),
              music_metadata_snapshot=novel.music_metadata if novel.music_path and plan.music_source == 'novel' else '{}',
              regenerated_sounds=json.dumps(regenerated_sounds),
              image_assets_snapshot=json.dumps(image_assets_snapshot), image_hashes_snapshot=json.dumps(image_hashes_snapshot), audio_hashes_snapshot=json.dumps(audio_hashes_snapshot),
              reference_snapshot=json.dumps(references),
              resolution=data.resolution, render_quality=data.render_quality, video_encoder=data.video_encoder, embed_subtitles=data.embed_subtitles, normalize_audio=data.normalize_audio, aspect_ratio=data.aspect_ratio, music_path=novel.music_path, music_source=plan.music_source, music_volume=data.music_volume, ducking_ratio=data.ducking_ratio, narrator_volume=data.narrator_volume,
              max_cost_micros=budget, monthly_limit_micros=estimate['monthly_limit_micros'] or 0, estimate_micros=estimate['estimated_paid_total_micros'])
    chapter.status='scheduled' if scheduled_at else 'queued'; db.add(job)
    if references:
        db.flush()
        for index, scene in enumerate(plan.scenes):
            reference = references.get(str(scene.timeline_id))
            if reference:
                reference['seed'] = comfy_seed(scene.visual_prompt, job.id * 1000 + index + 1 if index in regenerated else settings.seed_variant)
                reference['width'], reference['height'], reference['steps'] = settings.width, settings.height, settings.steps
        job.reference_snapshot = json.dumps(references)
    return job

@app.post('/api/chapters/{chapter_id}/jobs', status_code=202)
def start_job(chapter_id: int, data: JobCreate, idempotency_key: UUID | None = Header(default=None, alias='Idempotency-Key')):
    with Session() as db:
        scope = f'episode-job:{chapter_id}'
        payload = data.model_dump(mode='json')
        receipt = begin_creation(db, idempotency_key, scope, payload)
        if receipt: return obj(receipt_resources(db, receipt)[0])
        job = prepare_job(db, require(db, Chapter, chapter_id), data)
        if data.paid_confirmed and idempotency_key is None:
            raise HTTPException(400, 'Paid jobs require a recovery key; reload the studio and try again')
        job.creation_marker = str(idempotency_key) if idempotency_key else None
        try:
            db.flush(); save_receipt(db, idempotency_key, scope, payload, [job.id]); db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'A job is already active for this chapter') from exc
        return obj(job)

@app.post('/api/novels/{novel_id}/batch-jobs', status_code=202)
def start_batch(novel_id: int, data: BatchJobCreate):
    with Session() as db:
        require(db, Novel, novel_id)
        preferences = provider_selections(db)
        try: settings = configured_image_settings(preferences['image'], preferences['local_config'])
        except ValueError as exc: raise HTTPException(400, 'Invalid image configuration; check the selected provider and backend settings.') from exc
        if settings.provider in ('openai', 'runpod'):
            raise HTTPException(403, 'Batch paid generation is unavailable')
        if data.animation_mode != 'economy':
            try: video_settings=configured_local_video(preferences['video'],preferences['local_config'])
            except ValueError as exc: raise HTTPException(400,'Invalid animation provider settings.') from exc
            if video_settings and video_settings.provider in ('runpod_hailuo','runway_kling'):
                raise HTTPException(403,'Batch paid generation is unavailable; approve each episode separately')
        pending = []
        try:
            for chapter_id in data.chapter_ids:
                chapter = require(db, Chapter, chapter_id)
                if chapter.novel_id != novel_id: raise HTTPException(404, 'Chapter not found in this novel')
                if estimate_for_chapter(db, chapter, preferences)[2]['paid_required']:
                    raise HTTPException(403, 'Batch paid generation is unavailable; approve each episode separately')
                pending.append(prepare_job(db, chapter, data, preferences))
            db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'A chapter already has an active job; no jobs were queued') from exc
        return [obj(job) for job in pending]

@app.get('/api/summary')
def summary():
    with Session() as db:
        return {'completed_episodes': db.scalar(select(func.count(Job.id)).where(Job.status == 'completed')) or 0,
                'active_jobs': db.scalar(select(func.count(Job.id)).where(Job.status.in_(['queued', 'running']))) or 0}

@app.get('/api/jobs')
def jobs():
    with Session() as db: return [obj(x) for x in db.scalars(select(Job).order_by(Job.id.desc()).limit(100))]
@app.get('/api/chapters/{chapter_id}/jobs')
def chapter_jobs(chapter_id: int):
    with Session() as db:
        require(db, Chapter, chapter_id)
        return [obj(job) for job in db.scalars(select(Job).where(Job.chapter_id == chapter_id).order_by(Job.id.desc()).limit(100))]

@app.get('/api/jobs/{job_id}')
def get_job(job_id: int):
    with Session() as db: return obj(require(db, Job, job_id))
@app.post('/api/jobs/{job_id}/cancel')
def cancel(job_id: int):
    with Session() as db:
        job = require(db, Job, job_id)
        # The worker may claim a queued job between the read and this write.
        # Conditional updates ensure that case requests cancellation of the
        # running job instead of silently changing its status underneath it.
        future = db.execute(update(Job).where(Job.id == job_id, Job.status.in_(['scheduled','paused']))
                            .values(status='cancelled', stage='cancelled'))
        queued = None if future.rowcount else db.execute(update(Job).where(Job.id == job_id, Job.status == 'queued')
                            .values(status='cancelled', stage='cancelled'))
        if future.rowcount or (queued is not None and queued.rowcount):
            if future.rowcount:
                series = db.scalar(select(RecurringSeries).join(RecurringOccurrence, RecurringOccurrence.series_id == RecurringSeries.id).where(RecurringOccurrence.job_id == job_id))
                if series and series.status in ('active', 'paused'): series.status = 'cancelled'
            chapter = db.get(Chapter, job.chapter_id)
            active = db.scalar(select(Job.id).where(Job.chapter_id==job.chapter_id,Job.status.in_(['queued','running'])).limit(1))
            if not active and matches_plan(job, chapter): chapter.status = 'cancelled'
        else:
            running = db.execute(update(Job).where(Job.id == job_id, Job.status == 'running')
                                 .values(cancel_requested=1))
            if not running.rowcount: raise HTTPException(409, 'Job is not active')
        db.commit(); db.refresh(job); return obj(job)
@app.post('/api/jobs/{job_id}/pause')
def pause_scheduled_job(job_id: int):
    with Session() as db:
        require(db, Job, job_id)
        changed=db.execute(update(Job).where(Job.id==job_id, Job.status=='scheduled').values(status='paused',stage='Paused'))
        if not changed.rowcount: raise HTTPException(409, 'Only scheduled jobs can be paused')
        db.commit(); return obj(db.get(Job,job_id))

@app.post('/api/jobs/{job_id}/resume')
def resume_scheduled_job(job_id: int):
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        require(db, Job, job_id)
        series = db.scalar(select(RecurringSeries).join(RecurringOccurrence, RecurringOccurrence.series_id == RecurringSeries.id).where(RecurringOccurrence.job_id == job_id))
        if series and series.status != 'active': raise HTTPException(409, 'Resume the recurring series before resuming this occurrence')
        changed=db.execute(update(Job).where(Job.id==job_id, Job.status=='paused', Job.scheduled_at.is_not(None)).values(status='scheduled',stage='Scheduled'))
        if not changed.rowcount: raise HTTPException(409, 'Only paused scheduled jobs can be resumed')
        db.commit(); return obj(db.get(Job,job_id))

@app.post('/api/jobs/{job_id}/retry')
def retry(job_id: int, data: RetryRequest | None = None, idempotency_key: UUID | None = Header(default=None, alias='Idempotency-Key')):
    with Session() as db:
        # Serialize receipt, budget and state against retries and worker claims.
        scope=f'episode-retry:{job_id}';payload={'job_id':job_id,'max_images':data.max_images if data else None}
        if idempotency_key:
            receipt=begin_creation(db,idempotency_key,scope,payload)
            if receipt:return obj(receipt_resources(db,receipt)[0])
        else:
            db.execute(text('BEGIN IMMEDIATE'))
        job = require(db, Job, job_id)
        if job.status not in ('failed', 'cancelled'): raise HTTPException(409, 'Only failed or cancelled jobs can be retried')
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        if job.scheduled_at and job.scheduled_at > now:
            raise HTTPException(409, 'This job was scheduled for the future; create a new job to start now')
        if job.approval_expires_at and job.approval_expires_at <= now: raise HTTPException(409, 'Production approval expired; create a newly approved job')
        if db.scalar(select(Job.id).where(Job.chapter_id == job.chapter_id, Job.id != job.id, Job.status.in_(['queued','running']))):
            raise HTTPException(409, 'Another job is active for this chapter')
        occurrence = db.scalar(select(RecurringOccurrence).where(RecurringOccurrence.job_id == job.id))
        if occurrence:
            series = db.get(RecurringSeries, occurrence.series_id)
            template = db.get(Job, series.template_job_id) if series else None
            try: validate_occurrence_snapshot(job, template)
            except ValueError as exc: raise HTTPException(409, 'Recurring snapshot is incomplete or changed; create a new approved job') from exc
            if not series or series.status not in ('active', 'exhausted'):
                raise HTTPException(409, 'This recurring series is not active; resume it or create a new approved job')
            if data and data.max_images is not None and data.max_images != job.max_images:
                raise HTTPException(409, 'Recurring jobs retain their approved image limit; create a new approved job to change it')
        if data and data.max_images is not None:
            if data.max_images < job.images_attempted:
                raise HTTPException(400, 'The limit cannot be lower than the number of image attempts already reserved')
            job.max_images = data.max_images
        job.status='queued'; job.stage='queued'; job.progress=0; job.error=None; job.cancel_requested=0
        job.retry_marker=str(idempotency_key) if idempotency_key else None
        save_receipt(db,idempotency_key,scope,payload,[job_id])
        chapter = db.get(Chapter, job.chapter_id)
        if matches_plan(job, chapter): chapter.status = 'queued'
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'Another job is active for this chapter') from exc
        return obj(job)
@app.get('/api/storage')
def storage_usage(): return measure_storage(ROOT)

@app.get('/api/storage/presence')
def storage_presence():
    from ..services.storage_presence import inspect_references
    with Session() as db:
        return inspect_references(db, ROOT)

@app.delete('/api/jobs/{job_id}/output')
def archive_job_output(job_id: int):
    with Session() as db:
        # Serialize archive with cancellation and retry before touching files.
        db.execute(text('BEGIN IMMEDIATE'))
        job=require(db,Job,job_id)
        if job.status not in ('completed','failed','cancelled','archived'):
            raise HTTPException(409, 'Only finished jobs can have their outputs removed')
        episodes_path=ROOT/'episodes'
        episodes=episodes_path.resolve()
        raw=episodes_path/str(job_id)
        if episodes_path.is_symlink() or not episodes.is_relative_to(ROOT.resolve()) or raw.is_symlink() or not raw.resolve().is_relative_to(episodes):
            raise HTTPException(400, 'Episode storage path is invalid')
        if job.status=='completed':
            chapter=db.get(Chapter,job.chapter_id)
            if chapter and matches_plan(job,chapter): chapter.status='review'
        # Mark first: a crash or deletion error can leave a retryable orphan, but
        # never a completed record that promises media already deleted.
        job.status='archived';job.stage='Output removed';job.output=None
        db.commit()
    try:
        if raw.exists(): shutil.rmtree(raw)
    except OSError as exc:
        raise HTTPException(500, 'Job archived, but output removal failed; retry removal') from exc
    return {'id':job_id,'status':'archived'}

def episode_output_path(job_id: int, filename: str):
    """Reject symlinked output paths rather than serving unrelated local files."""
    episodes = ROOT / 'episodes'
    folder = episodes / str(job_id)
    path = folder / filename
    try:
        if episodes.is_symlink() or folder.is_symlink() or path.is_symlink(): return None
        if not folder.resolve().is_relative_to(ROOT.resolve()) or not path.resolve().is_relative_to(folder.resolve()): return None
        return path if path.is_file() else None
    except (OSError, RuntimeError):
        return None

@app.get('/api/jobs/{job_id}/exports')
def episode_exports(job_id: int):
    with Session() as db:
        job = require(db, Job, job_id)
        if job.status != 'completed': raise HTTPException(409, 'Episode is not complete')
    return {kind: episode_output_path(job_id, 'episode.' + kind) is not None for kind in ('mp4','mp3','m4a','srt')}

@app.get('/api/jobs/{job_id}/files/{kind}')
def file(job_id: int, kind: str):
    if kind not in ('mp4','mp3','m4a','srt'): raise HTTPException(404, 'Unknown export')
    with Session() as db:
        job = require(db, Job, job_id)
        if job.status != 'completed': raise HTTPException(409, 'Episode is not complete')
    path = episode_output_path(job_id, 'episode.' + kind)
    if path is None: raise HTTPException(404, 'Export not found')
    return FileResponse(path, filename=path.name, media_type={'mp4':'video/mp4','mp3':'audio/mpeg','m4a':'audio/mp4','srt':'application/x-subrip'}[kind], content_disposition_type='inline' if kind == 'mp4' else 'attachment')

@app.get('/api/jobs/{job_id}/reference-provenance')
def job_reference_provenance(job_id: int):
    with Session() as db:
        job = require(db, Job, job_id)
        references = json.loads(job.reference_snapshot or '{}')
        return {'job_id':job.id, 'scenes':{scene_id:{key:value for key,value in item.items() if key != 'path'} for scene_id,item in references.items()}}

@app.get('/api/jobs/{job_id}/timeline')
def job_timeline(job_id: int):
    with Session() as db:
        job = require(db, Job, job_id)
        if job.status != 'completed': raise HTTPException(409, 'Episode is not complete')
    path = episode_output_path(job_id, 'timeline.json')
    if path is None: raise HTTPException(404, 'Timing data is unavailable for this older episode')
    try:
        with path.open('rb') as source: data = source.read(10 * 1024 * 1024 + 1)
        if len(data) > 10 * 1024 * 1024: raise ValueError('Timing data exceeds the size limit')
        return json.loads(data)
    except (OSError, ValueError, UnicodeError) as exc: raise HTTPException(500, 'Episode timing data is unreadable') from exc

@app.get('/api/jobs/{job_id}/scenes')
def job_scenes(job_id: int):
    with Session() as db:
        job = require(db, Job, job_id)
        if job.status != 'completed': raise HTTPException(409, 'Episode is not complete')
        chapter = require(db, Chapter, job.chapter_id)
        plan = Plan.model_validate_json(job.plan_snapshot or chapter.plan)
        return [{'index': index, 'id': scene.id, 'description': scene.description,
                 'available': episode_output_path(job_id, f'scene-{index:04}.mp4') is not None}
                for index, scene in enumerate(plan.scenes)]

@app.get('/api/jobs/{job_id}/scenes/{index}/preview')
def scene_preview(job_id: int, index: int):
    if index < 0: raise HTTPException(404, 'Scene not found')
    scenes = job_scenes(job_id)
    if index >= len(scenes) or not scenes[index]['available']: raise HTTPException(404, 'Scene preview not found')
    path = episode_output_path(job_id, f'scene-{index:04}.mp4')
    if path is None: raise HTTPException(404, 'Scene preview not found')
    return FileResponse(path, filename=f'scene-{index+1}.mp4', media_type='video/mp4', content_disposition_type='inline')

@app.get('/api/jobs/{job_id}/scenes/{index}/artwork')
def scene_artwork(job_id:int,index:int):
    """Serve only verified existing artwork from a completed job; never generate it."""
    if index<0:raise HTTPException(404,'Scene artwork not found')
    timeline=job_timeline(job_id)
    scenes=timeline.get('scenes') if isinstance(timeline,dict) else None
    if not isinstance(scenes,list) or index>=len(scenes) or not isinstance(scenes[index],dict):raise HTTPException(404,'Scene artwork not found')
    provenance=scenes[index].get('image_provenance') or {}
    if not isinstance(provenance,dict):raise HTTPException(404,'Scene artwork not found')
    with Session() as db:
        job=require(db,Job,job_id);chapter=require(db,Chapter,job.chapter_id)
        if provenance.get('source')=='upload':
            asset_id=provenance.get('asset_id')
            asset=db.get(ImageAsset,asset_id) if isinstance(asset_id,int) and not isinstance(asset_id,bool) else None
            if not asset or asset.novel_id!=chapter.novel_id:raise HTTPException(404,'Scene artwork not found')
            path=ROOT/asset.path
            if path.is_symlink() or not path.resolve().is_relative_to(ROOT.resolve()) or not path.is_file():raise HTTPException(404,'Scene artwork not found')
        elif provenance.get('source')=='generated':
            key=provenance.get('cache_key')
            if not isinstance(key,str) or not re.fullmatch(r'[0-9a-f]{64}',key):raise HTTPException(404,'Scene artwork not found')
            folder=ROOT/'cache';path=folder/(key+'.png');sidecar=path.with_name(path.name+'.sha256')
            if folder.is_symlink() or path.is_symlink() or sidecar.is_symlink() or not path.is_file() or not sidecar.is_file():raise HTTPException(404,'Scene artwork not found')
            try:
                if path.stat().st_size>25*1024*1024 or hashlib.sha256(path.read_bytes()).hexdigest()+'\n'!=sidecar.read_text(encoding='ascii'):
                    raise ValueError('Changed cache')
            except (OSError,UnicodeError,ValueError) as exc:raise HTTPException(409,'Cached scene artwork is unavailable or changed') from exc
        else:raise HTTPException(404,'Scene artwork not found')
    return FileResponse(path,media_type='image/png',filename=f'scene-{index+1}.png',content_disposition_type='inline')
@app.post('/api/jobs/{job_id}/scenes/{index}/artwork/promote')
def promote_scene_artwork(job_id:int,index:int):
    """Copy a verified existing scene image into the project library, without generation."""
    from PIL import Image, UnidentifiedImageError
    response=scene_artwork(job_id,index);source=Path(response.path)
    try:
        content=source.read_bytes()
        if not content or len(content)>20*1024*1024:raise ValueError('Invalid size')
        if source.parent==ROOT/'cache' and hashlib.sha256(content).hexdigest()+'\n'!=source.with_name(source.name+'.sha256').read_text(encoding='ascii'):raise ValueError('Cached artwork changed')
        with Image.open(io.BytesIO(content)) as image:
            if image.format!='PNG' or image.width*image.height>16777216:raise ValueError('Invalid image')
            image.verify()
    except (OSError,ValueError,UnicodeError,UnidentifiedImageError,Image.DecompressionBombError) as exc:raise HTTPException(409,'The saved illustration is unavailable or invalid') from exc
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'));job=require(db,Job,job_id);chapter=require(db,Chapter,job.chapter_id)
        if job.status!='completed':raise HTTPException(409,'Episode is not complete')
        folder=ROOT/'novels'/str(chapter.novel_id)/'illustrations';folder.mkdir(parents=True,exist_ok=True)
        if folder.is_symlink():raise HTTPException(409,'Illustration storage is unavailable')
        target=folder/(hashlib.sha256(content).hexdigest()+'.png')
        if target.is_symlink():raise HTTPException(409,'Illustration storage is unavailable')
        relative=str(target.relative_to(ROOT));existing=db.scalar(select(ImageAsset).where(ImageAsset.novel_id==chapter.novel_id,ImageAsset.path==relative).limit(1))
        if target.exists():
            if not target.is_file() or hashlib.sha256(target.read_bytes()).digest()!=hashlib.sha256(content).digest():raise HTTPException(409,'Existing illustration storage changed')
        else:
            with tempfile.NamedTemporaryFile(dir=folder,suffix='.tmp',delete=False) as output:temporary=Path(output.name);output.write(content)
            try:temporary.replace(target)
            finally:temporary.unlink(missing_ok=True)
        if not existing:
            existing=ImageAsset(novel_id=chapter.novel_id,name=f'Episode {job_id} scene {index+1} artwork',path=relative);db.add(existing);db.flush()
        result={'asset_id':existing.id,'job_id':job_id,'scene_index':index};db.commit();return result

@app.websocket('/api/ws/jobs/{job_id}')
async def job_socket(ws: WebSocket, job_id: int):
    origin = ws.headers.get('origin')
    if not local_host_header(ws.headers) or (origin is not None and not local_browser_origin(origin)):
        await ws.close(code=1008)
        return
    await ws.accept(); last = None
    try:
        while True:
            with Session() as db:
                job = db.get(Job, job_id)
                state = ({'id':job.id,'chapter_id':job.chapter_id,'status':job.status,'stage':job.stage,
                          'progress':job.progress,'error':job.error,'scheduled_at':job.scheduled_at}
                         if job else {'error':'Job not found'})
            data = json.dumps(state, default=str)
            if data != last: await ws.send_text(data); last = data
            if not job or state['status'] in ('completed','failed','cancelled','archived'): break
            await asyncio.sleep(1)
    except (WebSocketDisconnect, OSError, RuntimeError): pass
    finally:
        # The client or server may already have closed the connection during shutdown.
        with suppress(WebSocketDisconnect, OSError, RuntimeError):
            await ws.close()
