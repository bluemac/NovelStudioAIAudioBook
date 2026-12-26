"""Bounded fixed-interval recurrence of a reviewed, immutable job snapshot."""
from datetime import datetime, timedelta, timezone
import json
import re
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from ..database.db import Session
from ..models import Chapter, Job, RecurringOccurrence, RecurringSeries
from ..jobs.state import matches_plan
from ..providers.image import ImageSettings
from ..providers.voice import VoiceSettings
from ..schemas import Plan
from .audio_integrity import used_audio_paths
from .creation_receipts import begin_creation, save_receipt, receipt_resources

router = APIRouter(prefix='/api/recurring-series', tags=['recurring production'])

# Copy only immutable production inputs, never attempts, leases, progress, or output.
SNAPSHOT_FIELDS = (
    'chapter_id', 'approval_expires_at', 'plan_snapshot', 'plan_revision_snapshot',
    'approved_estimate_token', 'voices_snapshot', 'animation_snapshot', 'voice_config', 'voice_overrides_snapshot',
    'voice_rates_snapshot', 'image_config', 'regenerate_images', 'regenerate_speech',
    'sound_snapshot', 'sound_metadata_snapshot', 'music_metadata_snapshot', 'regenerated_sounds',
    'image_assets_snapshot', 'image_hashes_snapshot', 'audio_hashes_snapshot', 'reference_snapshot', 'music_path', 'music_source', 'music_volume',
    'ducking_ratio', 'narrator_volume', 'max_images', 'max_cost_micros', 'monthly_limit_micros',
    'estimate_micros', 'resolution', 'render_quality', 'video_encoder', 'embed_subtitles', 'normalize_audio',
    'aspect_ratio',
)


def validate_template_snapshot(job: Job) -> None:
    """Require immutable inputs before a scheduled job can repeat."""
    try:
        if not all((job.plan_snapshot, job.voices_snapshot, job.voice_config, job.image_config)) or job.plan_revision_snapshot is None:
            raise ValueError('missing production snapshot')
        if job.image_hashes_snapshot is None or job.audio_hashes_snapshot is None:
            raise ValueError('missing asset hashes')
        plan = Plan.model_validate_json(job.plan_snapshot)
        if job.music_source != plan.music_source:
            raise ValueError('music source differs from the saved plan')
        voice = VoiceSettings.model_validate_json(job.voice_config)
        overrides = json.loads(job.voice_overrides_snapshot or '{}')
        if not isinstance(overrides, dict) or voice.provider in ('elevenlabs','runpod_voice','openai_realtime') or any(
                VoiceSettings.model_validate(config).provider in ('elevenlabs','runpod_voice','openai_realtime') for config in overrides.values()):
            raise ValueError('recurring production requires local voice providers')
        image = ImageSettings.model_validate_json(job.image_config)
        if image.provider not in ('mock', 'comfyui') or job.max_cost_micros != 0:
            raise ValueError('recurring production requires a local zero-budget provider')
        voices = json.loads(job.voices_snapshot)
        images = json.loads(job.image_assets_snapshot)
        sounds = json.loads(job.sound_snapshot)
        regenerated = json.loads(job.regenerated_sounds)
        image_hashes = json.loads(job.image_hashes_snapshot)
        audio_hashes = json.loads(job.audio_hashes_snapshot)
        if not all(isinstance(item, dict) for item in (voices, images, sounds, regenerated, image_hashes, audio_hashes)):
            raise ValueError('invalid snapshot mappings')
        if any(not isinstance(name, str) or not isinstance(voice, str) for name, voice in voices.items()):
            raise ValueError('invalid voice assignments')
        required_images = {str(asset_id) for scene in plan.scenes for asset_id in
                           (scene.image_asset_id, scene.parallax_mask_asset_id) if asset_id is not None}
        required_images.update(str(cut.image_asset_id) for scene in plan.scenes for cut in scene.visual_cuts)
        audio = used_audio_paths(plan, sounds, regenerated, job.music_source, job.music_path)
        if set(images) != required_images or set(images) != set(image_hashes) or set(audio) != set(audio_hashes):
            raise ValueError('asset hash snapshot does not match paths')
        for digest in (*image_hashes.values(), *audio_hashes.values()):
            if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
                raise ValueError('invalid asset hash')
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        raise ValueError('Recurring production requires a complete valid job snapshot; schedule a new template') from exc


def validate_occurrence_snapshot(job: Job, template: Job) -> None:
    validate_template_snapshot(template)
    validate_template_snapshot(job)
    if any(getattr(job, name) != getattr(template, name) for name in SNAPSHOT_FIELDS):
        raise ValueError('Recurring occurrence differs from approved template')

class RecurringCreate(BaseModel):
    template_job_id: int = Field(gt=0)
    interval_hours: int = Field(ge=1, le=720)
    max_occurrences: int = Field(ge=2, le=100)

class RecurringControl(BaseModel):
    expected_revision: int = Field(ge=1)

def series_view(db, series):
    occurrences = db.scalars(select(RecurringOccurrence).where(
        RecurringOccurrence.series_id == series.id).order_by(RecurringOccurrence.number)).all()
    return {'id': series.id, 'revision': series.revision, 'template_job_id': series.template_job_id,
            'interval_hours': series.interval_hours, 'max_occurrences': series.max_occurrences,
            'status': series.status, 'occurrences': [
                {'number': item.number, 'job_id': item.job_id, 'status': db.get(Job, item.job_id).status}
                for item in occurrences]}

@router.post('', status_code=201)
def create_series(data: RecurringCreate, idempotency_key: UUID | None = Header(default=None, alias='Idempotency-Key')):
    with Session() as db:
        scope=f'recurring:{data.template_job_id}'; payload=data.model_dump()
        if idempotency_key:
            receipt=begin_creation(db,idempotency_key,scope,payload)
            if receipt: return series_view(db,receipt_resources(db,receipt)[0])
        else:
            db.execute(text('BEGIN IMMEDIATE'))
        job = db.get(Job, data.template_job_id)
        if not job: raise HTTPException(404, 'Scheduled job not found')
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        if job.status != 'scheduled' or not job.scheduled_at or job.scheduled_at <= now:
            raise HTTPException(409, 'Choose a future scheduled job as the recurring template')
        final = job.scheduled_at + timedelta(hours=data.interval_hours * (data.max_occurrences - 1))
        if final > now + timedelta(days=366):
            raise HTTPException(400, 'Recurring schedules may span at most one year')
        if not job.approval_expires_at or job.approval_expires_at <= final:
            raise HTTPException(400, 'Approval must expire after the final occurrence')
        try:
            settings = ImageSettings.model_validate_json(job.image_config) if job.image_config else ImageSettings()
            if settings.provider not in ('mock', 'comfyui') or job.max_cost_micros != 0:
                raise HTTPException(403, 'Recurring production only supports zero-budget local image providers')
            if json.loads(job.regenerate_images or '[]') or json.loads(job.regenerate_speech or '[]') or json.loads(job.regenerated_sounds or '{}'):
                raise HTTPException(400, 'Recurring templates cannot include one-time asset regeneration')
        except (ValueError, TypeError) as exc:
            raise HTTPException(400, 'Scheduled job has invalid saved production settings') from exc
        try: validate_template_snapshot(job)
        except ValueError as exc: raise HTTPException(400, str(exc)) from exc
        if db.scalar(select(RecurringOccurrence.id).where(RecurringOccurrence.job_id == job.id)):
            raise HTTPException(409, 'Job already belongs to a recurring series')
        series = RecurringSeries(template_job_id=job.id, interval_hours=data.interval_hours,
                                 max_occurrences=data.max_occurrences, status='active',
                                 creation_marker=str(idempotency_key) if idempotency_key else None)
        db.add(series); db.flush()
        db.add(RecurringOccurrence(series_id=series.id, job_id=job.id, number=1))
        save_receipt(db,idempotency_key,scope,payload,[series.id])
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'Job already belongs to a recurring series') from exc
        return series_view(db, series)

@router.get('/{series_id}')
def get_series(series_id: int):
    with Session() as db:
        series = db.get(RecurringSeries, series_id)
        if not series: raise HTTPException(404, 'Recurring series not found')
        return series_view(db, series)

@router.get('')
def list_series():
    with Session() as db:
        return [series_view(db, series) for series in db.scalars(
            select(RecurringSeries).order_by(RecurringSeries.id.desc()).limit(100))]

@router.post('/{series_id}/{action}')
def control_series(series_id: int, action: str, data: RecurringControl | None = None):
    if action not in ('pause', 'resume', 'cancel'): raise HTTPException(404, 'Unknown series action')
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        series = db.get(RecurringSeries, series_id)
        if not series: raise HTTPException(404, 'Recurring series not found')
        if data and data.expected_revision != series.revision: raise HTTPException(409, 'Recurring series changed; refresh before trying again')
        required = 'paused' if action == 'resume' else 'active'
        if action == 'cancel' and series.status == 'paused': required = 'paused'
        if series.status != required: raise HTTPException(409, 'Recurring series cannot perform that action')
        template = db.get(Job, series.template_job_id)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        if action == 'resume':
            try: validate_template_snapshot(template)
            except ValueError as exc:
                raise HTTPException(409, 'Recurring template is incomplete or invalid; schedule a new series') from exc
            if not template.approval_expires_at or template.approval_expires_at <= now:
                raise HTTPException(409, 'Production approval is missing or expired')
        series.status = {'pause': 'paused', 'resume': 'active', 'cancel': 'cancelled'}[action]
        jobs = db.scalars(select(Job).join(RecurringOccurrence, RecurringOccurrence.job_id == Job.id).where(
            RecurringOccurrence.series_id == series.id, Job.status.in_(['scheduled', 'paused']))).all()
        for job in jobs:
            if action == 'pause' and job.status == 'scheduled': job.status='paused'; job.stage='Paused'
            elif action == 'resume' and job.status == 'paused': job.status='scheduled'; job.stage='Scheduled'
            elif action == 'cancel':
                job.status='cancelled'; job.stage='cancelled'
                busy = db.scalar(select(Job.id).where(Job.chapter_id == job.chapter_id, Job.status.in_(['queued', 'running'])).limit(1))
                chapter = db.get(Chapter, job.chapter_id)
                if not busy and chapter and matches_plan(job, chapter): chapter.status = 'cancelled'
        db.commit(); return series_view(db, series)

def advance_series(db, job: Job, now: datetime):
    """Create at most one future occurrence under caller's SQLite write lock."""
    occurrence = db.scalar(select(RecurringOccurrence).where(RecurringOccurrence.job_id == job.id))
    if not occurrence: return
    series = db.get(RecurringSeries, occurrence.series_id)
    if not series or series.status != 'active': return
    template = db.get(Job, series.template_job_id)
    try: validate_template_snapshot(template)
    except ValueError:
        series.status = 'failed'; return
    interval = timedelta(hours=series.interval_hours)
    # Count missed slots against the approved maximum; never replay a backlog.
    number = max(occurrence.number + 1, int((now - template.scheduled_at) // interval) + 2)
    if number > series.max_occurrences:
        series.status = 'exhausted'; return
    when = template.scheduled_at + interval * (number - 1)
    if not template.approval_expires_at or when >= template.approval_expires_at:
        series.status = 'expired'; return
    snapshot = {name: getattr(template, name) for name in SNAPSHOT_FIELDS}
    successor = Job(**snapshot, scheduled_at=when, status='scheduled', stage='Scheduled')
    db.add(successor); db.flush()
    db.add(RecurringOccurrence(series_id=series.id, job_id=successor.id, number=number))
