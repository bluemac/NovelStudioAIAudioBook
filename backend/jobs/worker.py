import hashlib
from contextvars import ContextVar
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import json
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
import threading
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
import httpx
from pydantic import ValidationError
from sqlalchemy import select, update, case, text, exists
from sqlalchemy.orm import aliased
from ..database.db import ROOT, Session
from ..models import Chapter, Character, Job, Novel, ProviderAttempt, ReferenceGenerationJob, PaidReferenceAttempt, CharacterReferenceItem, ImageAsset, RecurringSeries, RecurringOccurrence, VideoTranscription
from ..services.transcription import claim_transcription, execute_transcription
from ..providers import media
from ..providers.voice import VoiceSettings, effective_piper_revision, voice_provider
from ..providers.openai_realtime_speech import OpenAIRealtimeError
from ..providers.image import ImageSettings, image_provider, comfy_seed
from ..providers.video.local_http import LocalVideoSettings, LocalHTTPVideoProvider, probe_video
from ..providers.video.runway_kling import RunwayOutputHostError
from ..providers.video.runpod_hailuo import RunpodVideoError
from ..providers.video.lip_sync import LocalLipSyncSettings, LocalLipSyncProvider
from ..providers.video.comfy_svd import ComfySVDSettings, ComfySVDProvider
from ..schemas import Plan
from .state import matches_plan
from .single_worker import exclusive_worker
from .locks import cache_lock
from .provider_limits import provider_slot
from ..services.costing.budget import reserve_image_attempt, reserve_openai_image_attempt, record_provider_usage, paid_generation_enabled, reserve_or_resume_runpod, record_runpod_submission, monthly_reserved, configured_monthly_limit
from ..services.costing.attempts import begin_attempt, mark_uncertain, record_response
from ..providers.elevenlabs_voice import ElevenLabsSettings
from ..services.animation import overlapping_scenes_graph, visual_cuts_graph, camera_filter, transition_filter, visual_crossfade_graph, masked_parallax_graph, validate_parallax_dimensions
from ..services.sound_synthesis import synthesize_sound
from ..services.image_integrity import verify_image_hashes
from ..services.audio_integrity import used_audio_paths, verify_audio_hashes
from ..services.asset_copies import copy_snapshot_paths
from ..services.cache_integrity import ensure_image_cache_integrity, ensure_audio_cache_integrity, ensure_cache_integrity, ensure_missing_cache_may_be_created
from ..providers.sound.local_http import LocalSoundRecipe, SoundSubmissionUncertain, UNCERTAIN_SOUND_MESSAGE, SoundCacheDamaged, DAMAGED_SOUND_MESSAGE, generate_cached as generate_local_sound
from ..services.audio_mixing import music_mix_filter, multitrack_music_filter
from ..services.provider_preferences import selections as provider_selections
from ..services.visual_style import LIVE_ACTION_FANTASY
from ..services.encoding import video_encoder_args
from ..services.recurring import advance_series, validate_occurrence_snapshot
from ..services.costing.video import HailuoVideoSettings, RunwayKlingSettings
from ..services.paid_video import generate_paid_video
from ..services.paid_runpod_voice import generate_paid_runpod_voice, RunpodVoiceSubmissionUncertain
from ..providers.runpod_voice import RunpodVoiceSettings

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
def motion_prompt_for_time(scene, scene_seconds, measured_segments=None, clip_duration=None):
    """Resolve source anchors against measured speech; timing within speech is approximate."""
    resolved=[]
    by_id={str(segment.id):(start,end) for segment,(start,end,_) in zip(scene.segments,measured_segments or ())}
    for take in scene.animation_takes:
        position=take.start
        bounds=by_id.get(str(take.anchor_segment_id)) if take.anchor_segment_id else None
        if bounds and take.anchor_fraction is not None:
            position=bounds[0]+(bounds[1]-bounds[0])*take.anchor_fraction
        resolved.append((position,take))
    resolved.sort(key=lambda value:value[0])
    selected=next(((position,take) for position,take in reversed(resolved) if position<=scene_seconds),None)
    if not resolved:
        return scene.animation_prompt
    if selected and selected[0] < scene_seconds:
        prompt = ('Continue from the established ending pose and camera side; do not restart the preceding action. '
                  'Maintain continuity with this prior direction: ' + selected[1].motion_prompt)
    elif selected:
        prompt = selected[1].motion_prompt
    else:
        prompt = "Hold the established composition with restrained movement until the narrated action begins."
    if clip_duration is not None:
        upcoming = [(position, take) for position, take in resolved
                    if scene_seconds < position < scene_seconds + clip_duration]
        for position, take in upcoming:
            direction = f" At approximately {position-scene_seconds:.1f} seconds into this clip: {take.motion_prompt}"
            if len(prompt) + len(direction) > 2000:
                raise RuntimeError('Cinematic directions exceed the provider prompt limit; shorten the takes before rendering')
            prompt += direction
    if len(prompt) > 2000:
        raise RuntimeError('Cinematic directions exceed the provider prompt limit; shorten the takes before rendering')
    return prompt


def animation_fit_filter(width, height, cinematic=False):
    """Fill cinematic output without stretching; retain legacy letterboxing otherwise."""
    if cinematic:
        return f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1'
    return f'scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1'


def unique_motion_seconds(provider, clip_duration, measured_duration=None):
    """Avoid counting looped ComfyUI SVD frames as newly generated motion."""
    if provider == 'comfyui_svd': return min(clip_duration, 25/6)
    if measured_duration is not None: return min(clip_duration, measured_duration)
    return clip_duration


def continuation_frame_is_usable(path):
    """Reject extreme exposure or nearly featureless frames; not a face/blur detector."""
    from PIL import Image, ImageFilter, ImageStat
    try:
        with Image.open(path) as image:
            gray=image.convert('L').resize((64,64))
            histogram=gray.histogram()
            edge=ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES).crop((1,1,63,63))).mean[0]
        return (sum(histogram[:5]) < 0.98*4096 and sum(histogram[251:]) < 0.98*4096 and edge>=0.5)
    except (OSError, ValueError):
        return False


FFMPEG = os.environ.get('FFMPEG', 'ffmpeg')
FFPROBE = os.environ.get('FFPROBE', 'ffprobe')
_active_job: ContextVar[int | None] = ContextVar('active_job', default=None)
_active_lease: ContextVar[str | None] = ContextVar('active_lease', default=None)
INPUT_COPY_MARKER = '.novelstudio-input-copy-v1'
ATTEMPT_MARKER = '.novelstudio-render-attempt-v1'

def compatible_paid_animation(cache, identity, item_key, check_cancel):
    """Find an identical, completed animation from an earlier job of this chapter.

    Keep the historical job-specific request hashes intact. An existing attempt
    in the current job always takes precedence, including an uncertain attempt.
    """
    job_id = identity['job']
    with Session() as db:
        current = db.get(Job, job_id)
        if not current or db.scalar(select(ProviderAttempt.id).where(
                ProviderAttempt.job_id == job_id, ProviderAttempt.category == 'video',
                ProviderAttempt.item_key == item_key).limit(1)):
            return None
        prior = list(db.execute(select(Job.id, ProviderAttempt.request_hash).join(
            ProviderAttempt, ProviderAttempt.job_id == Job.id).where(
            Job.chapter_id == current.chapter_id, Job.id != job_id, Job.status == 'completed',
            ProviderAttempt.category == 'video', ProviderAttempt.item_key == item_key,
            ProviderAttempt.status.in_(['response_received', 'confirmed'])).order_by(Job.id.desc())))
    for prior_id, request_hash in prior:
        previous_identity = {**identity, 'job': prior_id}
        digest = hashlib.sha256(json.dumps(previous_identity, sort_keys=True).encode()).hexdigest()
        if digest != request_hash: continue
        candidate = cache / ('video-' + digest + '.mp4')
        if not candidate.exists() and not candidate.is_symlink(): continue
        sidecar = candidate.with_name(candidate.name + '.sha256')
        if not sidecar.is_file() or sidecar.is_symlink(): continue
        with cache_lock(candidate, check_cancel):
            ensure_cache_integrity(candidate, 'animation', check_cancel)
        return candidate, prior_id
    return None

class PaidVoiceSubmissionUncertain(RuntimeError):
    pass

class PaidReferenceSubmissionUncertain(RuntimeError):
    pass


def cleanup_render_attempt(root, job_id, owner):
    """Remove only a marked directory belonging to one worker attempt."""
    if not re.fullmatch(r'[0-9]+', str(job_id)) or not isinstance(owner, str) or not re.fullmatch(r'[a-f0-9]{32}', owner): return
    episodes = root / 'episodes'; job = episodes / str(job_id); attempts = job / '.attempts'; path = attempts / owner
    marker = path / ATTEMPT_MARKER
    try:
        if any(part.is_symlink() for part in (episodes, job, attempts, path, marker)): return
        if not path.resolve().is_relative_to(root.resolve()) or not path.is_dir() or not marker.is_file(): return
        shutil.rmtree(path)
        try: attempts.rmdir()
        except OSError: pass  # Other attempts or user-owned files remain.
    except (OSError, RuntimeError) as exc:
        logging.warning('Could not remove render attempt: %s', type(exc).__name__)


def cleanup_abandoned_render_attempts(root):
    """Call only while the exclusive supervisor lock excludes live workers."""
    episodes = root / 'episodes'
    try:
        if episodes.is_symlink() or not episodes.is_dir(): return
        for job in episodes.iterdir():
            if job.is_symlink() or not job.is_dir() or not re.fullmatch(r'[0-9]+', job.name): continue
            attempts = job / '.attempts'
            if attempts.is_symlink() or not attempts.is_dir(): continue
            for path in attempts.iterdir(): cleanup_render_attempt(root, job.name, path.name)
    except OSError as exc:
        logging.warning('Could not inspect abandoned render attempts: %s', type(exc).__name__)


def cleanup_abandoned_input_copies(root):
    """Run only while holding the sole worker lock and before claiming jobs."""
    cache = root / 'cache'
    if not cache.is_dir() or not cache.resolve().is_relative_to(root.resolve()): return
    for path in cache.iterdir():
        if not re.fullmatch(r'job-[0-9]+-inputs-[a-z0-9_]{8}', path.name): continue
        marker = path / INPUT_COPY_MARKER
        if path.is_symlink() or not path.is_dir() or marker.is_symlink() or not marker.is_file(): continue
        try: shutil.rmtree(path)
        except OSError as exc: logging.warning('Could not remove abandoned input copy: %s', type(exc).__name__)

def current_piper_revision():
    with Session() as db:
        return effective_piper_revision(provider_selections(db)['local_config'])

def public_job_error(exc: Exception) -> str:
    """Keep provider response bodies and URLs out of persistent job history."""
    if isinstance(exc, SoundSubmissionUncertain):
        return UNCERTAIN_SOUND_MESSAGE
    if isinstance(exc, SoundCacheDamaged):
        return DAMAGED_SOUND_MESSAGE
    if isinstance(exc, InterruptedError):
        return 'Cancelled by user' if str(exc) == 'Cancelled by user' else 'Worker interrupted; retry the job.'
    if isinstance(exc, httpx.HTTPError):
        return 'A local provider request failed; check the provider connection and configuration.'
    if isinstance(exc, ValidationError):
        return 'Provider or job data failed validation; check the plan and provider configuration.'
    if isinstance(exc, OSError):
        return 'A local file or executable is unavailable; check storage and backend configuration.'
    return str(exc)

@contextmanager
def provider_failure_boundary(category: str):
    """Do not persist arbitrary external service payloads in job history."""
    try:
        yield
    except (InterruptedError, SoundSubmissionUncertain, SoundCacheDamaged, PaidVoiceSubmissionUncertain, RunpodVoiceSubmissionUncertain, PaidReferenceSubmissionUncertain, RunwayOutputHostError):
        raise
    except OpenAIRealtimeError as exc:
        logging.warning('OpenAI Realtime speech failed: %s', exc.code)
        raise
    except RunpodVideoError as exc:
        logging.warning('RunPod video failed after submission: %s', exc.code)
        raise
    except Exception as exc:
        logging.warning('%s provider failed: %s', category, type(exc).__name__)
        raise RuntimeError(f'{category.capitalize()} provider failed; check its configuration and logs.') from exc

def run(args):
    """Run a media command while allowing a running job to be cancelled."""
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        while True:
            try:
                process.communicate(timeout=1)
                break
            except subprocess.TimeoutExpired:
                job_id = _active_job.get()
                if job_id is not None:
                    with Session() as db:
                        job = db.get(Job, job_id)
                        if job is None or job.cancel_requested: raise InterruptedError('Cancelled by user')
                        if job.status != 'running' or (_active_lease.get() and job.lease_owner != _active_lease.get()):
                            raise InterruptedError('Worker lease lost')
        if process.returncode:
            logging.warning('Media process failed with exit code %s', process.returncode)
            raise RuntimeError(f'Media processing failed (exit code {process.returncode}); check render settings and input assets.')
    finally:
        # Also stop the child if the database check itself fails. Otherwise an
        # exceptional exit could leave a long render running in the background.
        if process.poll() is None:
            process.terminate()
            try: process.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill(); process.communicate()
def duration(path):
    try:
        p = subprocess.run([FFPROBE, '-v', 'error', '-protocol_whitelist', 'file,pipe', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', str(path)], capture_output=True, text=True, check=True, timeout=30)
        seconds = float(p.stdout.strip())
        if not math.isfinite(seconds) or seconds <= 0: raise ValueError('Invalid duration')
        return seconds
    except (ValueError, subprocess.SubprocessError, OSError) as exc:
        raise RuntimeError(f'Could not measure a valid media duration for {Path(path).name}') from exc
def subtitle_text(text):
    # SRT uses blank lines and arrows as structure. Flatten arbitrary source
    # text so a novel cannot inject or split cues, and escape display markup.
    import html
    cleaned = ' '.join(''.join(ch if ch.isprintable() else ' ' for ch in text).split())
    return html.escape(cleaned.replace('-->', '→'), quote=False)

def sound_cue_offset(cue, segments, measured_segments):
    """Resolve an optional speech anchor against measured speech start times."""
    if cue.anchor_segment_id is None: return cue.offset
    for segment,(start,end,_) in zip(segments,measured_segments):
        if segment.id==cue.anchor_segment_id: return start+(end-start)*(cue.anchor_fraction or 0)+cue.offset
    raise RuntimeError('A sound cue references a missing speech segment')

def segment_subtitle(segment):
    """Use the optional edited caption without changing the synthesized speech."""
    return segment.text if segment.subtitle_text is None else segment.subtitle_text

def stamp(seconds):
    ms = round(seconds * 1000); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'
def checkpoint(job_id, stage, progress):
    with Session() as db:
        condition=[Job.id==job_id,Job.status=='running',Job.cancel_requested==0]
        if _active_lease.get(): condition.append(Job.lease_owner==_active_lease.get())
        result=db.execute(update(Job).where(*condition).values(stage=stage,progress=progress))
        if not result.rowcount:
            db.rollback()
            job=db.get(Job,job_id)
            raise InterruptedError('Cancelled by user' if not job or job.cancel_requested else 'Worker lease lost')
        db.commit()

def reserve_paid_voice(job_id, item_key, request_hash, settings, text, approval, attempt_ids):
    """Reserve before dispatch; a previous attempt is never a retry permit."""
    if settings.provider=='openai_realtime':
        from ..providers.openai_realtime_speech import OpenAIRealtimeSettings
        pricing=OpenAIRealtimeSettings(voice_map=settings.openai_realtime_voice_map,max_cost_micros=settings.openai_realtime_max_cost_micros)
    else:
        pricing = ElevenLabsSettings(model=settings.elevenlabs_model,
            voice_map=settings.elevenlabs_voice_map,
            micros_per_1000_characters=settings.elevenlabs_micros_per_1000_characters)
    amount = pricing.estimate_segment_micros(text)
    attempt, created = begin_attempt(job_id, provider=settings.provider, category='voice',
        item_key=item_key, request_hash=request_hash, estimate_micros=amount,
        reserve_micros=amount, approved_estimate_token=approval)
    if not created:
        raise PaidVoiceSubmissionUncertain('The previous paid voice submission may have been billed; automatic resubmission is disabled')
    attempt_ids.append(attempt)
    return True

def produce(job_id):
    # Copies are scoped to this attempt and removed even if generation fails.
    # A process crash can leave a directory behind for storage cleanup.
    cache = ROOT / 'cache'
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f'job-{job_id}-inputs-', dir=cache) as directory:
        (Path(directory) / INPUT_COPY_MARKER).touch(exist_ok=False)
        return produce_with_inputs(job_id, Path(directory))


def produce_with_inputs(job_id, input_dir):
    with Session() as db:
        job = db.get(Job, job_id); chapter = db.get(Chapter, job.chapter_id); novel = db.get(Novel, chapter.novel_id)
        plan = Plan.model_validate_json(job.plan_snapshot or chapter.plan)
        voices = json.loads(job.voices_snapshot) if job.voices_snapshot else {c.name: c.voice_id for c in db.scalars(select(Character).where(Character.novel_id == novel.id))}
        # Pre-migration jobs have no rate snapshot and keep the original 1x behavior.
        voice_rates = json.loads(job.voice_rates_snapshot) if job.voice_rates_snapshot else {}
        voice_settings = VoiceSettings.model_validate_json(job.voice_config) if job.voice_config else VoiceSettings()
        voice_overrides = {name: VoiceSettings.model_validate(config) for name, config in json.loads(job.voice_overrides_snapshot or '{}').items()}
        approved_estimate_token = job.approved_estimate_token
        if any(voice_overrides.get(segment.speaker, voice_settings).provider in ('elevenlabs','runpod_voice','openai_realtime')
               for scene in plan.scenes for segment in scene.segments) and not paid_generation_enabled():
            raise RuntimeError('Paid speech generation is disabled; no provider request was made')
        # Existing jobs created before this migration remain on the original mock provider.
        settings = ImageSettings.model_validate_json(job.image_config) if job.image_config else ImageSettings()
        dimensions = {'preview': (640, 360), '720p': (1280, 720), '1080p': (1920, 1080), '4k': (3840, 2160)}
        music_path = job.music_path
        music_metadata = json.loads(job.music_metadata_snapshot or '{}')
        music_source = job.music_source or 'novel'
        music_volume = job.music_volume
        ducking_ratio = job.ducking_ratio
        narrator_volume = job.narrator_volume
        embed_subtitles = bool(job.embed_subtitles)
        normalize_audio = bool(job.normalize_audio)
        regenerated = set(json.loads(job.regenerate_images or '[]'))
        regenerated_speech = {(item['scene'], item['segment']) for item in json.loads(job.regenerate_speech or '[]')}
        sound_paths = json.loads(job.sound_snapshot or '{}')
        sound_metadata = json.loads(job.sound_metadata_snapshot or '{}')
        regenerated_sounds = json.loads(job.regenerated_sounds or '{}')
        novel_id = novel.id
        image_paths = json.loads(job.image_assets_snapshot or '{}')
        image_hashes = json.loads(job.image_hashes_snapshot) if job.image_hashes_snapshot is not None else None
        audio_hashes = json.loads(job.audio_hashes_snapshot) if job.audio_hashes_snapshot is not None else None
        references = json.loads(job.reference_snapshot or '{}')
        animation_snapshot = json.loads(job.animation_snapshot) if job.animation_snapshot else None
        animation_allocations = {item['scene_id']: item for item in animation_snapshot['allocations']} if animation_snapshot else {}
        video_data = animation_snapshot['settings'] if animation_snapshot else None
        video_settings = (ComfySVDSettings.model_validate(video_data) if video_data.get('provider') == 'comfyui_svd'
            else HailuoVideoSettings.model_validate(video_data) if video_data.get('provider') == 'runpod_hailuo'
            else RunwayKlingSettings.model_validate(video_data) if video_data.get('provider') == 'runway_kling'
            else LocalVideoSettings.model_validate(video_data)) if video_data else None
        lip_config = animation_snapshot.get('lip_sync') if animation_snapshot else None
        lip_settings = LocalLipSyncSettings.model_validate(lip_config['settings']) if lip_config else None
        video_encoder = job.video_encoder
        encoding = video_encoder_args(video_encoder, job.render_quality, job.resolution)
        width, height = dimensions[job.resolution]
        if job.aspect_ratio == '9:16': width, height = height, width
        if any(index < 0 or index >= len(plan.scenes) for index in regenerated):
            raise RuntimeError('An image regeneration selection is outside the saved plan')
    if settings.provider in ('openai', 'runpod') and not paid_generation_enabled():
        raise RuntimeError('Paid image generation is disabled; enable it explicitly in backend configuration')
    if video_settings and video_settings.provider in ('runpod_hailuo','runway_kling') and not paid_generation_enabled():
        raise RuntimeError('Paid video generation is disabled; no provider request was made')
    last_asset_check = 0.0
    def check_asset_cancel():
        nonlocal last_asset_check
        now = time.monotonic()
        if not last_asset_check or now - last_asset_check >= 0.5:
            checkpoint(job_id, 'Verifying saved assets', 2)
            last_asset_check = now
    if image_hashes is not None:
        try:
            image_paths = copy_snapshot_paths(ROOT, input_dir / 'images', image_paths, check_asset_cancel)
            verify_image_hashes(ROOT, image_paths, image_hashes, check_asset_cancel)
        except ValueError as exc: raise RuntimeError(str(exc)) from exc
    if audio_hashes is not None:
        try:
            audio_paths = used_audio_paths(plan, sound_paths, regenerated_sounds, music_source, music_path)
            audio_paths = copy_snapshot_paths(ROOT, input_dir / 'audio', audio_paths, check_asset_cancel)
            verify_audio_hashes(ROOT, audio_paths, audio_hashes, check_asset_cancel)
            for key, path in audio_paths.items():
                if key == 'music': music_path = path
                elif key.startswith('sound:'): sound_paths[key[6:]] = path
        except ValueError as exc: raise RuntimeError(str(exc)) from exc
    if references:
        try:
            reference_paths = {key: value['path'] for key, value in references.items()}
            reference_hashes = {key: value['sha256'] for key, value in references.items()}
            reference_paths = copy_snapshot_paths(ROOT, input_dir / 'references', reference_paths, check_asset_cancel)
            verify_image_hashes(ROOT, reference_paths, reference_hashes, check_asset_cancel)
            references = {key: {**value, 'path': reference_paths[key]} for key, value in references.items()}
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise RuntimeError('The saved character reference snapshot is missing or damaged') from exc
    episodes_root = ROOT / 'episodes'
    episode_folder = episodes_root / str(job_id)
    attempts = episode_folder / '.attempts'
    folder = attempts / _active_lease.get() if _active_lease.get() else episode_folder
    try:
        unsafe = any(path.is_symlink() for path in (episodes_root, episode_folder, attempts, folder))
        contained = folder.resolve().is_relative_to(ROOT.resolve())
    except (OSError, RuntimeError) as exc:
        raise RuntimeError('Episode output directory is unavailable or unsafe; check storage') from exc
    if unsafe or not contained:
        raise RuntimeError('Episode output directory is unavailable or unsafe; check storage')
    folder.mkdir(parents=True, exist_ok=True)
    if _active_lease.get() and re.fullmatch(r'[a-f0-9]{32}', _active_lease.get()):
        (folder / ATTEMPT_MARKER).touch(exist_ok=True)
    cache = ROOT / 'cache'; cache.mkdir(exist_ok=True)
    scenes = []; subtitles = []; timeline_scenes = []; music_clips = []; offset = 0.0; sub_no = 0
    # These procedural assets are cheap, local, and deterministic. Keep them
    # scoped to the attempt so a stale shared cache cannot change a render.
    attempt_silences = {}
    attempt_particles = None
    def particle_asset():
        nonlocal attempt_particles
        if attempt_particles is None:
            result = folder / 'particles-v1.png'
            temporary = folder / 'particles-v1.tmp.png'
            try:
                media.particle_overlay(temporary)
                temporary.replace(result)
            finally: temporary.unlink(missing_ok=True)
            attempt_particles = result
        return attempt_particles
    for si, scene in enumerate(plan.scenes):
        incoming_overlap = plan.scenes[si-1].overlap_to_next if si else 0
        if incoming_overlap:
            if incoming_overlap >= timeline_scenes[-1]['duration']:
                raise RuntimeError(f'Scene {si} is too short for its transition')
            offset -= incoming_overlap
        checkpoint(job_id, f'Generating scene {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))
        audio = []; scene_subtitles = []; scene_offset = 0.0
        def append_silence(seconds):
            nonlocal scene_offset
            silence_key = hashlib.sha256(f'silence-v1:{seconds:.6f}'.encode()).hexdigest()
            silence = attempt_silences.get(silence_key)
            if silence is None:
                silence = folder / (silence_key + '.wav')
                tmp_silence = folder / (silence_key + '.tmp.wav')
                try:
                    run([FFMPEG, '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo',
                         '-t', str(seconds), '-c:a', 'pcm_s16le', str(tmp_silence)])
                    tmp_silence.replace(silence)
                finally: tmp_silence.unlink(missing_ok=True)
                attempt_silences[silence_key] = silence
            audio.append(silence)
            scene_offset += duration(silence)
        for segment_index, segment in enumerate(scene.segments):
            if segment.start_offset is not None:
                if segment.start_offset + 0.001 < scene_offset:
                    raise RuntimeError(f'Scene {si + 1} segment {segment_index + 1} starts before earlier measured speech or its pause ends ({scene_offset:.2f}s); move it later or use automatic timing')
                if segment.start_offset > scene_offset + 0.001:
                    append_silence(segment.start_offset - scene_offset)
            voice = voices.get(segment.speaker, 'en-us')
            speed = voice_rates.get(segment.speaker, 1.0)
            segment_settings = voice_overrides.get(segment.speaker, voice_settings)
            speech_key = ['speech-v2', voice, segment.emotion, segment.text]
            if speed != 1.0: speech_key.extend(['speed', speed])
            if segment_settings.provider != 'system': speech_key.extend(['provider', segment_settings.cache_dump()])
            if (si, segment_index) in regenerated_speech:
                speech_key.extend(['regenerate', job_id, si, segment_index])
            key = hashlib.sha256(json.dumps(speech_key, ensure_ascii=False).encode()).hexdigest()
            wav = cache / (key + '.wav')
            pending_voice = cache / (key + '.voice.pending')
            with cache_lock(wav, lambda: checkpoint(job_id, f'Generating scene {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))):
                if not wav.exists() and not wav.is_symlink():
                    try: ensure_missing_cache_may_be_created(wav, 'audio')
                    except ValueError as exc: raise RuntimeError(str(exc)) from exc
                    if segment_settings.provider=='local_http' and (pending_voice.exists() or pending_voice.is_symlink()):
                        raise RuntimeError('The previous voice submission may still have run. Check the local voice service, then select this segment for regeneration in a new episode job if needed.')
                    tmp = folder / (key + '.tmp.wav')
                    if segment_settings.provider in ('runpod_voice','openai_realtime') and (tmp.exists() or tmp.is_symlink()):
                        raise RuntimeError('A previous temporary voice file needs review before retrying')
                    paid_attempt = []
                    def authorize_voice():
                        return reserve_paid_voice(job_id, f'{si}:{segment_index}', key, segment_settings,
                                                  segment.text, approved_estimate_token, paid_attempt)
                    try:
                        with provider_slot('voice', lambda: checkpoint(job_id, f'Generating scene {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))):
                            if segment_settings.provider=='local_http':
                                checkpoint(job_id, f'Generating scene {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))
                                with pending_voice.open('x',encoding='utf-8') as marker:
                                    marker.write('Submission outcome may be unknown; do not automatically resubmit.\n')
                            with provider_failure_boundary('voice'):
                                check=lambda: checkpoint(job_id, f'Generating scene {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))
                                if segment_settings.provider == 'runpod_voice':
                                    pricing=RunpodVoiceSettings(voice_map=segment_settings.runpod_voice_map,
                                        micros_per_1000_characters=segment_settings.runpod_micros_per_1000_characters)
                                    generate_paid_runpod_voice(job_id,f'{si}:{segment_index}',key,pricing.estimate_segment_micros(segment.text),
                                        approved_estimate_token,segment.text,voice,tmp,segment.emotion,speed,segment_settings,check)
                                else:
                                    provider = (voice_provider(segment_settings, current_piper_revision) if segment_settings.provider == 'piper'
                                        else voice_provider(segment_settings, authorize_paid=authorize_voice) if segment_settings.provider in ('elevenlabs','openai_realtime')
                                        else voice_provider(segment_settings))
                                    provider.synthesize(segment.text, voice, tmp, segment.emotion, speed, check)
                        if paid_attempt: record_response(paid_attempt[0])
                        tmp.replace(wav)
                    except Exception as exc:
                        if paid_attempt:
                            try: mark_uncertain(paid_attempt[0], cancelled=isinstance(exc, InterruptedError))
                            except Exception: logging.exception('Could not mark paid voice attempt uncertain')
                        raise
                    finally: tmp.unlink(missing_ok=True)
                try: ensure_audio_cache_integrity(wav, check_asset_cancel)
                except ValueError as exc: raise RuntimeError(str(exc)) from exc
                if segment_settings.provider=='local_http': pending_voice.unlink(missing_ok=True)
            # Normalize every segment before concatenation; local voices can have
            # different sample rates and channel layouts across providers.
            gain = (narrator_volume if segment.speaker == 'Narrator' else 1.0) * segment.volume
            normal_key = f'pcm-v1:{key}' if gain == 1.0 else f'pcm-v2:{key}:gain:{gain}'
            normalized = cache / (hashlib.sha256(normal_key.encode()).hexdigest() + '.wav')
            with cache_lock(normalized, lambda: checkpoint(job_id, f'Generating scene {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))):
                if not normalized.exists():
                    try: ensure_missing_cache_may_be_created(normalized, 'audio')
                    except ValueError as exc: raise RuntimeError(str(exc)) from exc
                    tmp_normalized = folder / (normalized.stem + '.tmp.wav')
                    command = [FFMPEG, '-loglevel', 'error', '-y', '-i', str(wav), '-ar', '44100', '-ac', '2']
                    if gain != 1.0: command += ['-af', f'volume={gain},alimiter=limit=0.95:level=0:latency=1']
                    run(command + ['-c:a', 'pcm_s16le', str(tmp_normalized)])
                    tmp_normalized.replace(normalized)
                try: ensure_audio_cache_integrity(normalized, check_asset_cancel)
                except ValueError as exc: raise RuntimeError(str(exc)) from exc
            d = duration(normalized); audio.append(normalized)
            scene_subtitles.append((scene_offset, scene_offset + d, segment_subtitle(segment)))
            scene_offset += d
            if segment_index < len(scene.segments) - 1 and segment.pause_after:
                # Silence is cached independently from speech.
                append_silence(segment.pause_after)
        if scene.image_asset_id is not None and si not in regenerated:
            relative = image_paths.get(str(scene.image_asset_id))
            pic = (ROOT / relative).resolve() if relative else None
            if not pic or not pic.is_relative_to(ROOT) or not pic.is_file():
                raise RuntimeError('An illustration in the saved job is unavailable')
        else:
            scene_settings = settings.model_copy(update={'seed_variant': job_id * 1000 + si + 1}) if si in regenerated else settings
            reference = references.get(str(scene.timeline_id))
            if scene.reference_item_id is not None and not reference:
                raise RuntimeError('The saved character reference snapshot is unavailable')
            key = scene_settings.cache_key(scene.visual_prompt, str(reference['reference_id']) + ':' + reference['sha256'] if reference else None)
            pic = cache / (key + '.png')
            pending_image = cache / (key + '.image.pending')
            with cache_lock(pic, lambda: checkpoint(job_id, f'Generating scene {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))):
                if not pic.exists() and not pic.is_symlink():
                    try: ensure_missing_cache_may_be_created(pic, 'image')
                    except ValueError as exc: raise RuntimeError(str(exc)) from exc
                    if settings.provider == 'comfyui' and (pending_image.exists() or pending_image.is_symlink()):
                        raise RuntimeError('The previous scene image submission may still have run. Check ComfyUI, then select this scene for regeneration in a new episode job if needed.')
                    tmp = folder / (key + '.tmp.png')
                    try:
                        check = lambda: checkpoint(job_id, f'Generating image {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))
                        reference_path = None
                        if reference:
                            if settings.provider not in ('comfyui', 'runpod'): raise RuntimeError('Image provider cannot condition on a reference')
                            reference_path = (ROOT / reference['path']).resolve()
                            if not reference_path.is_relative_to(ROOT) or not reference_path.is_file() or hashlib.sha256(reference_path.read_bytes()).hexdigest() != reference['sha256']:
                                raise RuntimeError('The saved character reference snapshot is missing or damaged')
                        if settings.provider == 'runpod':
                            intent_id, reservation_id, remote_id = reserve_or_resume_runpod(job_id, key, settings.price_micros)
                            with provider_slot('comfyui' if settings.provider == 'comfyui' else 'image', check):
                                with provider_failure_boundary('image'):
                                    usage = image_provider(scene_settings).generate(scene.visual_prompt, tmp, check, remote_id=remote_id,
                                        on_submitted=lambda remote: record_runpod_submission(intent_id, remote), reference=reference_path)
                        else:
                            reservation_id = (reserve_openai_image_attempt(job_id, key, settings.price_micros) if settings.provider == 'openai'
                                              else reserve_image_attempt(job_id, settings.price_micros, settings.provider))
                            with provider_slot('comfyui' if settings.provider == 'comfyui' else 'image', check):
                                if settings.provider == 'comfyui':
                                    check()
                                    with pending_image.open('x',encoding='utf-8') as marker:
                                        marker.write('Submission outcome may be unknown; do not automatically resubmit.\n')
                                with provider_failure_boundary('image'):
                                    if reference_path:
                                        usage = image_provider(scene_settings).generate(scene.visual_prompt, tmp, check, reference=reference_path)
                                    else:
                                        usage = image_provider(scene_settings).generate(scene.visual_prompt, tmp, check)
                        record_provider_usage(reservation_id, usage)
                        tmp.replace(pic)
                    finally:
                        tmp.unlink(missing_ok=True)
                try: ensure_image_cache_integrity(pic, check_asset_cancel)
                except ValueError as exc: raise RuntimeError(str(exc)) from exc
                if settings.provider == 'comfyui': pending_image.unlink(missing_ok=True)
        image_provenance = ({'source':'upload', 'asset_id':scene.image_asset_id} if scene.image_asset_id is not None and si not in regenerated else {'source':'generated', 'provider':scene_settings.provider, 'model':scene_settings.checkpoint or scene_settings.openai_model or None, 'model_revision':scene_settings.model_revision or None, 'seed':comfy_seed(scene.visual_prompt, scene_settings.seed_variant) if scene_settings.provider in ('comfyui', 'runpod') else None, 'reference_id':reference['reference_id'] if reference else None, 'workflow':'comfyui-img2img-v1' if reference else None, 'cache_key':key})
        clip = folder / f'scene-{si:04}.mp4'
        # Rebuild the inexpensive assembly on retry, while reusing costly source assets.
        scene_audio = folder / f'scene-{si:04}.wav'
        concat = folder / f'audio-{si:04}.txt'
        concat.write_text(''.join("file '" + str(p).replace("'", "'\\''") + "'\n" for p in audio))
        run([FFMPEG, '-loglevel', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(concat), '-ar', '44100', '-ac', '2', str(scene_audio)])
        d = duration(scene_audio)
        if scene.target_duration is not None:
            if scene.target_duration + 0.001 < d:
                raise RuntimeError(f'Scene {si + 1} target duration ({scene.target_duration:.2f}s) is shorter than its measured speech and pauses ({d:.2f}s); increase it or use automatic duration')
            if scene.target_duration > d + 0.001:
                padded_audio = folder / f'scene-{si:04}-padded.wav'
                run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(scene_audio), '-af', 'apad',
                     '-t', str(scene.target_duration), '-c:a', 'pcm_s16le', str(padded_audio)])
                scene_audio = padded_audio
                d = duration(scene_audio)
        sound_provenance = {}
        cue_offsets={str(cue.id):sound_cue_offset(cue,scene.segments,scene_subtitles) for cue in scene.sound_cues}
        if scene.sound_cues:
            inputs = [FFMPEG, '-loglevel', 'error', '-y', '-i', str(scene_audio)]
            filters = []
            for cue_index, cue in enumerate(scene.sound_cues):
                resolved_offset=cue_offsets[str(cue.id)]
                if resolved_offset >= d:
                    raise RuntimeError(f'Scene {si + 1} sound cue {cue_index + 1} starts at {resolved_offset:.2f}s, outside the measured scene duration ({d:.2f}s)')
                recipe = regenerated_sounds.get(str(cue.id))
                if recipe:
                    # Job-specific deterministic variants are cached across retries.
                    key = f'{job_id}:{cue.id}:{recipe["seed"]}'.encode()
                    variant_seed = int(hashlib.sha256(key).hexdigest()[:8], 16) % 2147483648
                    if variant_seed == recipe['seed']: variant_seed = (variant_seed + 1) % 2147483648
                    sound_provenance[str(cue.id)] = {**{key:value for key,value in recipe.items() if key != 'url'}, 'seed':variant_seed}
                    if recipe.get('provider') == 'local-http-v1':
                        local_recipe = LocalSoundRecipe.model_validate({**recipe, 'seed':variant_seed})
                        with provider_slot('sound', lambda: checkpoint(job_id, f'Generating sound for scene {si+1}', 5 + int(75 * si / len(plan.scenes)))):
                            with provider_failure_boundary('sound'):
                                relative = generate_local_sound(novel_id, local_recipe, f'job:{job_id}:cue:{cue.id}', lambda: checkpoint(job_id, f'Generating sound for scene {si+1}', 5 + int(75 * si / len(plan.scenes))))
                    else:
                        relative, _ = synthesize_sound(novel_id, recipe['kind'], recipe['duration'], variant_seed, recipe.get('algorithm', 'procedural-v2'))
                else:
                    relative = sound_paths.get(str(cue.asset_id))
                path = (ROOT / relative).resolve() if relative else None
                if not path or not path.is_relative_to(ROOT) or not path.is_file():
                    raise RuntimeError('A sound effect in the saved job is unavailable')
                inputs += ['-protocol_whitelist', 'file,pipe', '-i', str(path)]
                delay = round(resolved_offset * 1000)
                cue_filters = ['aresample=44100', 'aformat=channel_layouts=stereo', f'volume={cue.volume * scene.sound_gain}']
                if cue.fade_in or cue.fade_out:
                    available = min(duration(path), d - resolved_offset)
                    if cue.fade_in:
                        cue_filters.append(f'afade=t=in:st=0:d={min(cue.fade_in, available):.6f}')
                    if cue.fade_out:
                        fade = min(cue.fade_out, available)
                        cue_filters.append(f'afade=t=out:st={max(0.0, available-fade):.6f}:d={fade:.6f}')
                cue_filters.append(f'adelay={delay}:all=1')
                filters.append(f'[{cue_index+1}:a]{",".join(cue_filters)}[s{cue_index}]')
            tracks = '[0:a]' + ''.join(f'[s{index}]' for index in range(len(scene.sound_cues)))
            filters.append(f'{tracks}amix=inputs={len(scene.sound_cues)+1}:duration=first:normalize=0,alimiter=limit=0.95:level=0:latency=1[a]')
            mixed_audio = folder / f'scene-{si:04}-effects.wav'
            run(inputs + ['-filter_complex', ';'.join(filters), '-map', '[a]', '-ar', '44100', '-ac', '2', '-c:a', 'pcm_s16le', str(mixed_audio)])
            scene_audio = mixed_audio
            d = duration(scene_audio)
        # Give the video encoder a few frames of trailing silence. Container
        # rounding and AAC priming can otherwise make a clip end just before
        # the measured last spoken sample, especially at scene boundaries.
        padded_audio = folder / f'scene-{si:04}-render-padding.wav'
        run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(scene_audio),
             '-af', 'apad=pad_dur=0.125', '-c:a', 'pcm_s16le', str(padded_audio)])
        scene_audio = padded_audio
        d = duration(scene_audio)
        for cue in scene.music_clips:
            if cue.offset >= d:
                raise RuntimeError(f'Scene {si + 1} music clip starts outside the measured scene duration')
            relative = sound_paths.get(str(cue.asset_id))
            path = (ROOT / relative).resolve() if relative else None
            if not path or not path.is_relative_to(ROOT) or not path.is_file():
                raise RuntimeError('A music clip in the saved job is unavailable')
            music_clips.append({**cue.model_dump(mode='json'), 'start': offset + cue.offset, 'path': str(path), 'scene': si})
        animation = animation_allocations.get(str(scene.timeline_id))
        if animation and scene.parallax_mask_asset_id is not None:
            raise RuntimeError('Mask-based parallax cannot be combined with generated animation')
        animation_path = None
        animation_paths = []
        animation_status = 'economy'
        animation_partial = False
        animation_failure_reason = None
        animation_reused_jobs = []
        covered = 0.0
        paid_animation = bool(video_settings and video_settings.provider in ('runpod_hailuo','runway_kling'))
        if animation and not scene.visual_cuts and not scene.visual_effects and (paid_animation or d <= animation['allocated_seconds']):
            paid_video = video_settings.provider in ('runpod_hailuo','runway_kling')
            if paid_video:
                durations = animation.get('clips', [animation['allocated_seconds']])
                if (not isinstance(durations,list) or not durations or len(durations)>20 or
                    any(isinstance(value,bool) or value not in (6,10) for value in durations) or
                    sum(durations)!=animation['allocated_seconds'] or
                    animation.get('continuation') not in (None,'previous_frame')):
                    raise RuntimeError('The saved paid animation allocation is invalid')
                durations = [int(value) for value in durations]
            else:
                durations = [d]
            covered = 0.0
            try:
                for clip_index, clip_duration in enumerate(durations):
                    if covered >= d: break
                    clip_stage = (f'Animating scene {si+1} of {len(plan.scenes)} (clip {clip_index+1} of up to {len(durations)})'
                                  if len(durations)>1 else f'Animating scene {si+1} of {len(plan.scenes)}')
                    clip_image = pic
                    if clip_index and animation.get('continuation') == 'previous_frame':
                        # Carry visual state forward using a frame near the end.
                        # The image is extracted only from the previous generated
                        # clip and is included in this clip's request identity.
                        clip_image = folder / f'scene-{si:04}-animation-frame-{clip_index:02}.png'
                        if clip_image.is_symlink(): raise RuntimeError('Animation frame storage is unavailable')
                        run([FFMPEG,'-loglevel','error','-y','-sseof','-0.1','-protocol_whitelist','file,pipe',
                             '-i',str(animation_paths[-1]),'-map','0:v:0','-frames:v','1','-update','1',str(clip_image)])
                        if clip_image.is_symlink() or not clip_image.is_file(): raise RuntimeError('Could not extract an animation continuation frame')
                        if (scene.animation_takes or scene.visual_prompt.startswith(LIVE_ACTION_FANTASY)) and not continuation_frame_is_usable(clip_image):
                            raise RuntimeError('The continuation frame is nearly black, white or featureless; review the existing clip before generating the next one')
                    # Existing snapshots without takes retain their original request identity.
                    motion_prompt = motion_prompt_for_time(scene, covered, scene_subtitles, clip_duration)
                    video_identity={'job':job_id, 'scene':str(scene.timeline_id),
                        'image_sha256':hashlib.sha256(clip_image.read_bytes()).hexdigest(), 'prompt':motion_prompt,
                        'duration':d, 'settings':video_settings.model_dump()}
                    if paid_video: video_identity['clip_duration']=clip_duration
                    # Preserve the first clip's identity for previously queued jobs.
                    if clip_index: video_identity['clip_index']=clip_index
                    digest = hashlib.sha256(json.dumps(video_identity,sort_keys=True).encode()).hexdigest()
                    clip_path = cache / ('video-' + digest + '.mp4')
                    marker = cache / ('video-' + digest + '.pending')
                    temp_video = (folder if paid_video else cache) / ('video-' + digest + '.tmp.mp4')
                    if paid_video and (temp_video.exists() or temp_video.is_symlink()):
                        raise RuntimeError('A previous temporary animation file needs review before retrying')
                    try:
                        candidate=animation_snapshot.get('candidates',{}).get(str(scene.timeline_id)) if clip_index==0 else None
                        if candidate:
                            path=ROOT/candidate['path']
                            if (path.is_symlink() or not path.resolve().is_relative_to(ROOT) or not path.is_file() or candidate['clip_seconds']!=clip_duration
                                    or path.stat().st_size>100*1024*1024 or candidate['prompt']!=motion_prompt or hashlib.sha256(clip_image.read_bytes()).hexdigest()!=candidate['image_sha256']
                                    or hashlib.sha256(path.read_bytes()).hexdigest()!=candidate['sha256']):
                                raise RuntimeError('The approved animation candidate or its source has changed')
                            clip_path=path
                        if (paid_video and not candidate and si not in regenerated and str(scene.timeline_id) not in animation_snapshot.get('regenerate_scene_ids', [])
                                and not clip_path.exists() and not clip_path.is_symlink()
                                and not marker.exists() and not marker.is_symlink()):
                            item='scene:'+str(scene.timeline_id)+(f':clip:{clip_index}' if clip_index else '')
                            previous=compatible_paid_animation(cache, video_identity, item, check_asset_cancel)
                            if previous:
                                clip_path, prior_job_id = previous
                                animation_reused_jobs.append(prior_job_id)
                        if clip_path.exists() or clip_path.is_symlink():
                            ensure_cache_integrity(clip_path, 'animation', check_asset_cancel)
                            if video_settings.provider=='runway_kling': probe_video(clip_path,clip_duration,require_silent=True)
                            elif video_settings.provider=='runpod_hailuo': probe_video(clip_path,clip_duration,upper_tolerance=0.15)
                            else: probe_video(clip_path,clip_duration)
                            marker.unlink(missing_ok=True)
                        else:
                            ensure_missing_cache_may_be_created(clip_path, 'animation')
                            if not paid_video and (marker.exists() or marker.is_symlink()):
                                raise RuntimeError('A previous local animation submission has an unknown outcome; review it before retrying')
                            with provider_slot('comfyui' if video_settings.provider == 'comfyui_svd' else 'video', lambda: checkpoint(job_id, clip_stage, 5 + int(75 * si / len(plan.scenes)))):
                                checkpoint(job_id, clip_stage, 5 + int(75 * si / len(plan.scenes)))
                                if not paid_video:
                                    with marker.open('x') as pending: pending.write('Submission outcome may be unknown; do not automatically resubmit.')
                                with provider_failure_boundary('animation'):
                                    check=lambda: checkpoint(job_id, clip_stage, 5 + int(75 * si / len(plan.scenes)))
                                    if paid_video:
                                        price=video_settings.price_6s_micros if clip_duration==6 else video_settings.price_10s_micros
                                        item='scene:'+str(scene.timeline_id)+(f':clip:{clip_index}' if clip_index else '')
                                        if video_settings.provider=='runway_kling':
                                            from ..providers.video.runway_kling import RunwayKlingProvider
                                            generate_paid_video(job_id,item,digest,price,approved_estimate_token,
                                                clip_image,motion_prompt,clip_duration,temp_video,check,
                                                provider=RunwayKlingProvider(video_settings),provider_name='runway_kling')
                                        else:
                                            from ..providers.video.runpod_hailuo import RunpodHailuoProvider
                                            generate_paid_video(job_id,item,digest,price,approved_estimate_token,
                                                clip_image,motion_prompt,clip_duration,temp_video,check,
                                                provider=(RunpodHailuoProvider() if video_settings.go_fast else RunpodHailuoProvider(go_fast=False)))
                                    else:
                                        provider = ComfySVDProvider(video_settings) if video_settings.provider == 'comfyui_svd' else LocalHTTPVideoProvider(video_settings)
                                        provider.generate(pic,motion_prompt,d,temp_video,check,digest)
                            temp_video.replace(clip_path)
                            ensure_cache_integrity(clip_path, 'animation', check_asset_cancel)
                            marker.unlink(missing_ok=True)
                        animation_paths.append(clip_path)
                        # Clip containers may be slightly shorter than their
                        # advertised length; base the held-frame decision on
                        # measured material rather than the allocation alone.
                        covered += unique_motion_seconds(video_settings.provider,clip_duration,
                                                         duration(clip_path) if paid_video else None)
                    finally: temp_video.unlink(missing_ok=True)
                animation_path = animation_paths[0] if animation_paths else None
                animation_status = video_settings.provider
                animation_partial = d > covered + 0.001
                if video_settings.provider == 'comfyui_svd':
                    animation_failure_reason = ('ComfyUI SVD is image-conditioned and does not follow the motion text; '
                        'its short source animation is looped for longer scenes.' if animation_partial else
                        'ComfyUI SVD is image-conditioned and does not follow the motion text.')
            except (OSError, RuntimeError, ValueError, httpx.HTTPError) as exc:
                if isinstance(exc, InterruptedError): raise
                if paid_video and animation_snapshot.get('failure_policy', 'fail') != 'fallback': raise
                # Preserve all submission markers, including paid attempts, so
                # fallback never resubmits a possibly billable request.
                # Preserve uncertain-submission markers so a later retry never
                # resubmits automatically. Render the approved still instead.
                logging.warning('Animation unavailable for scene %s: %s', si+1, type(exc).__name__)
                if animation_paths:
                    # Keep completed clips in the render and hold the last frame for
                    # the remainder. Never resubmit the failed/uncertain request.
                    animation_path = animation_paths[0]
                    animation_status = video_settings.provider
                    animation_partial = True
                    animation_failure_reason = 'A later animation clip failed or requires review; earlier clips were retained and the remaining scene uses a held frame. No request was resubmitted.'
                    if 'continuation frame' in str(exc):
                        animation_failure_reason = 'The continuation frame was nearly black, white or featureless; earlier clips were retained and the remaining scene uses a held frame. Review the existing clip before generating more.'
                else:
                    animation_path = None; covered = 0.0
                    animation_status = 'economy_fallback'
                    animation_failure_reason = ('The paid animation request failed or its outcome is uncertain; still artwork was used and the request was not resubmitted.' if paid_video else 'The local animation provider was unavailable or failed; still artwork was used.')
        elif animation:
            animation_status = 'economy_fallback'
            animation_failure_reason = 'The scene effects or measured speech duration were incompatible with the animation allocation.'
        lip_status = 'not_requested' if not lip_settings else 'unsupported_scene'
        if (lip_settings and animation_path and len(animation_paths) == 1 and not animation_partial and len(scene.segments) == 1 and scene.segments[0].kind == 'dialogue'
                and scene.segments[0].speaker != 'Narrator' and not scene.sound_cues and not scene.music_clips
                and (scene.segments[0].start_offset or 0) == 0):
            sync_key = hashlib.sha256(json.dumps({'job':job_id, 'scene':str(scene.timeline_id),
                'video':hashlib.sha256(animation_path.read_bytes()).hexdigest(), 'speech':hashlib.sha256(scene_audio.read_bytes()).hexdigest(),
                'duration':d, 'settings':lip_settings.model_dump()},sort_keys=True).encode()).hexdigest()
            sync_path = cache / ('lip-' + sync_key + '.mp4')
            marker = cache / ('lip-' + sync_key + '.pending')
            temp_sync = cache / ('lip-' + sync_key + '.tmp.mp4')
            try:
                if sync_path.exists() or sync_path.is_symlink():
                    ensure_cache_integrity(sync_path, 'lip sync', check_asset_cancel)
                    probe_video(sync_path,d)
                    marker.unlink(missing_ok=True)
                else:
                    ensure_missing_cache_may_be_created(sync_path, 'lip sync')
                    if marker.exists() or marker.is_symlink():
                        raise RuntimeError('A previous lip-sync submission has an unknown outcome; review it before retrying')
                    with provider_slot('lip_sync', lambda: checkpoint(job_id, f'Lip-syncing scene {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))):
                        checkpoint(job_id, f'Lip-syncing scene {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))
                        with marker.open('x') as pending: pending.write('Submission outcome may be unknown; do not automatically resubmit.')
                        with provider_failure_boundary('lip sync'):
                            LocalLipSyncProvider(lip_settings).synchronize(animation_path,scene_audio,d,temp_sync,
                                lambda: checkpoint(job_id, f'Lip-syncing scene {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes))),sync_key)
                    temp_sync.replace(sync_path)
                    ensure_cache_integrity(sync_path, 'lip sync', check_asset_cancel)
                    marker.unlink(missing_ok=True)
                animation_path=sync_path;lip_status='local_http'
            except (OSError, RuntimeError, ValueError, httpx.HTTPError) as exc:
                # A failed or uncertain local submission retains the original animation.
                # InterruptedError must still cancel the job.
                if isinstance(exc, InterruptedError): raise
                logging.warning('Lip sync unavailable for scene %s: %s', si+1, type(exc).__name__)
                lip_status='original_animation_fallback'
            finally: temp_sync.unlink(missing_ok=True)
        if scene.parallax_mask_asset_id is not None and (animation_path or si in regenerated or scene.visual_cuts):
            raise RuntimeError('Mask-based parallax requires its original still illustration without cuts or animation')
        if animation_path:
            if len(animation_paths)>1:
                inputs=[FFMPEG,'-loglevel','error','-y']
                filters=[]
                for clip_index,path in enumerate(animation_paths):
                    inputs += ['-protocol_whitelist','file,pipe','-i',str(path)]
                    trim = f'trim=duration={durations[clip_index]},' if paid_animation else ''
                    filters.append(f'[{clip_index}:v]{trim}fps=24,{animation_fit_filter(width,height,bool(scene.animation_takes) or scene.visual_prompt.startswith(LIVE_ACTION_FANTASY))},format=yuv420p,setpts=PTS-STARTPTS[v{clip_index}]')
                inputs += ['-protocol_whitelist','file,pipe','-i',str(scene_audio)]
                tracks=''.join(f'[v{index}]' for index in range(len(animation_paths)))
                filters.append(f'{tracks}concat=n={len(animation_paths)}:v=1:a=0,tpad=stop_mode=clone:stop_duration={d+0.15:.3f},'+transition_filter(scene.transition,d)+'[v]')
                run(inputs+['-filter_complex',';'.join(filters),'-map','[v]','-map',f'{len(animation_paths)}:a:0','-t',str(d),*encoding,'-c:a','aac','-b:a','128k','-shortest',str(clip)])
            else:
                trim = f'trim=duration={durations[0]},setpts=PTS-STARTPTS,' if paid_animation else ''
                filters = trim + f'tpad=stop_mode=clone:stop_duration={d+0.15:.3f},' + animation_fit_filter(width,height,bool(scene.animation_takes) or scene.visual_prompt.startswith(LIVE_ACTION_FANTASY)) + ',' + transition_filter(scene.transition,d)
                run([FFMPEG, '-loglevel','error','-y','-protocol_whitelist','file,pipe','-i',str(animation_path),'-i',str(scene_audio),'-vf',filters,'-map','0:v:0','-map','1:a:0','-t',str(d),*encoding,'-c:a','aac','-b:a','128k','-shortest',str(clip)])
        elif scene.parallax_mask_asset_id is not None:
            relative = image_paths.get(str(scene.parallax_mask_asset_id))
            mask = (ROOT / relative).resolve() if relative else None
            if not mask or not mask.is_relative_to(ROOT) or not mask.is_file():
                raise RuntimeError('The saved parallax mask is unavailable')
            try: validate_parallax_dimensions(pic, mask)
            except ValueError as exc: raise RuntimeError(str(exc)) from exc
            particles_enabled = 'particles' in scene.visual_effects
            filters = masked_parallax_graph(scene.camera, width, height, d, scene.transition, particles_enabled, 'animated_lighting' in scene.visual_effects)
            inputs = [FFMPEG, '-loglevel', 'error', '-y', '-loop', '1', '-framerate', '24', '-i', str(pic),
                      '-loop', '1', '-framerate', '24', '-i', str(mask)]
            if particles_enabled:
                particles = particle_asset()
                inputs += ['-loop', '1', '-framerate', '24', '-i', str(particles)]
            inputs += ['-i', str(scene_audio)]
            run(inputs + ['-filter_complex', filters, '-map', '[v]', '-map', f'{3 if particles_enabled else 2}:a', '-t', str(d),
                          *encoding, '-c:a', 'aac', '-b:a', '128k', '-shortest', str(clip)])
        elif scene.visual_cuts:
            cuts = [pic]
            for cut in scene.visual_cuts:
                relative = image_paths.get(str(cut.image_asset_id))
                path = (ROOT / relative).resolve() if relative else None
                if not path or not path.is_relative_to(ROOT) or not path.is_file():
                    raise RuntimeError('A visual cut in the saved job is unavailable')
                cuts.append(path)
            try:
                filters = visual_cuts_graph([scene.camera] + [cut.camera for cut in scene.visual_cuts],
                    [0] + [cut.offset for cut in scene.visual_cuts], width, height, d, scene.transition, 'particles' in scene.visual_effects, 'animated_lighting' in scene.visual_effects)
            except ValueError as exc: raise RuntimeError(str(exc)) from exc
            inputs = [FFMPEG, '-loglevel', 'error', '-y']
            for path in cuts: inputs += ['-loop', '1', '-framerate', '24', '-i', str(path)]
            if 'particles' in scene.visual_effects:
                particles = particle_asset()
                inputs += ['-loop', '1', '-framerate', '24', '-i', str(particles)]
            audio_index = len(cuts) + ('particles' in scene.visual_effects)
            run(inputs + ['-i', str(scene_audio), '-filter_complex', filters, '-map', '[v]', '-map', f'{audio_index}:a', '-t', str(d),
                *encoding, '-c:a', 'aac', '-b:a', '128k', '-shortest', str(clip)])
        elif 'particles' in scene.visual_effects:
            particles = particle_asset()
            filters = (f"[0:v]{camera_filter(scene.camera, width, height, d)}[base];"
                       f"[1:v]scale={width}:{height},format=rgba,split=2[p1][p2];"
                       "[base][p1]overlay=x=0:y='-mod(t*12,H)':shortest=1[v1];"
                       f"[v1][p2]overlay=x=0:y='H-mod(t*12,H)':shortest=1[composite];[composite]"
                       + ("eq=brightness='0.035*sin(t*0.6)':eval=frame," if 'animated_lighting' in scene.visual_effects else '')
                       + f"{transition_filter(scene.transition, d)}[v]")
            run([FFMPEG, '-loglevel', 'error', '-y', '-loop', '1', '-framerate', '24', '-i', str(pic),
                 '-loop', '1', '-framerate', '24', '-i', str(particles), '-i', str(scene_audio),
                 '-filter_complex', filters, '-map', '[v]', '-map', '2:a', '-t', str(d),
                 *encoding, '-c:a', 'aac', '-b:a', '128k', '-shortest', str(clip)])
        else:
            lighting = ",eq=brightness='0.035*sin(t*0.6)':eval=frame" if 'animated_lighting' in scene.visual_effects else ''
            run([FFMPEG, '-loglevel', 'error', '-y', '-loop', '1', '-framerate', '24', '-i', str(pic), '-i', str(scene_audio), '-vf', camera_filter(scene.camera, width, height, d) + lighting + ',' + transition_filter(scene.transition, d), '-t', str(d), *encoding, '-c:a', 'aac', '-b:a', '128k', '-shortest', str(clip)])
        # Concatenated container durations include codec/frame padding. Base the next
        # scene's subtitles on those measured durations rather than raw speech totals.
        clip_duration = duration(clip)
        if any(end > clip_duration + 0.001 for _, end, _ in scene_subtitles):
            logging.warning('Scene %s duration mismatch: rendered %.3fs, last speech ends %.3fs',
                            si + 1, clip_duration, max(end for _, end, _ in scene_subtitles))
            raise RuntimeError(f'Scene {si+1} rendered shorter than its measured speech; retry rendering')
        outgoing_overlap = scene.overlap_to_next
        if incoming_overlap + outgoing_overlap >= clip_duration:
            raise RuntimeError(f'Scene {si+1} is too short for its transitions')
        if incoming_overlap:
            previous_speech = timeline_scenes[-1]['speech']
            if any(item['end'] > offset + 0.001 for item in previous_speech):
                raise RuntimeError(f'Scene {si} speech enters the outgoing transition; add trailing silence or reduce the overlap')
            if scene_subtitles and scene_subtitles[0][0] + 0.001 < incoming_overlap:
                raise RuntimeError(f'Scene {si+1} speech enters the incoming transition; add leading silence or reduce the overlap')
        for start, end, spoken_text in scene_subtitles:
            end = min(end, clip_duration)
            if end <= start or not spoken_text.strip(): continue
            sub_no += 1
            subtitles.append(f'{sub_no}\n{stamp(offset+start)} --> {stamp(offset+end)}\n{subtitle_text(spoken_text)}\n')
        timeline_scenes.append({'index':si, 'id':scene.id, 'description':scene.description,
            'start':offset, 'duration':clip_duration,
            'image_provenance': image_provenance,
            'parallax_mask_asset_id':scene.parallax_mask_asset_id,
            'animation': {'status':animation_status, 'allocated_seconds':animation['allocated_seconds'] if animation else 0, 'measured_seconds':d, 'generated_seconds':min(covered,d) if animation_path else 0, 'fallback_reason':animation_failure_reason, 'partial':animation_partial, 'clip_count':len(animation_paths), 'reused_from_job_ids':animation_reused_jobs, 'candidate_id':(animation_snapshot.get('candidates',{}).get(str(scene.timeline_id),{}).get('token') if animation_snapshot else None), 'provider':animation_status if animation_status in ('local_http','comfyui_svd','runpod_hailuo','runway_kling') else None, 'lip_sync':lip_status},
            'speech':[{'id':str(segment.id), 'index':index, 'kind':segment.kind, 'speaker':segment.speaker,
                       'voice_provider':voice_overrides.get(segment.speaker, voice_settings).provider,
                       'voice_id':voices.get(segment.speaker, 'en-us'),
                       'start':offset + start, 'end':offset + min(end, clip_duration)}
                      for index, (segment, (start, end, _)) in enumerate(zip(scene.segments, scene_subtitles))
                      if start < clip_duration],
            'visual_cuts':[{'id':str(cut.id), 'asset_id':cut.image_asset_id, 'start':offset + cut.offset} for cut in scene.visual_cuts],
            'sound_cues':[{'id':str(cue.id), 'index':index, 'asset_id':cue.asset_id, 'start':offset + cue_offsets[str(cue.id)], 'anchor_segment_id':str(cue.anchor_segment_id) if cue.anchor_segment_id else None, 'volume':cue.volume, 'track_gain':scene.sound_gain, 'fade_in':cue.fade_in, 'fade_out':cue.fade_out,
                           'regenerated':str(cue.id) in regenerated_sounds, 'generation':sound_provenance.get(str(cue.id))}
                          for index, cue in enumerate(scene.sound_cues)]})
        offset += clip_duration
        scenes.append(clip)
    checkpoint(job_id, 'Rendering episode', 85)
    merged = folder / 'assembled.mp4'
    real_overlaps = [scene.overlap_to_next for scene in plan.scenes[:-1]]
    if any(real_overlaps):
        try:
            graph = overlapping_scenes_graph([item['duration'] for item in timeline_scenes], real_overlaps)
        except ValueError as exc: raise RuntimeError(str(exc)) from exc
        inputs = [FFMPEG, '-loglevel', 'error', '-y']
        for scene_clip in scenes: inputs += ['-i', str(scene_clip)]
        run(inputs + ['-filter_complex', graph, '-map', '[outv]', '-map', '[outa]',
                      *encoding, '-c:a', 'aac',
                      '-t', str(offset), str(merged)])
    else:
        listing = folder / 'scenes.txt'
        listing.write_text(''.join("file '" + str(p).replace("'", "'\\''") + "'\n" for p in scenes))
        run([FFMPEG, '-loglevel', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(listing), '-c', 'copy', str(merged)])
        overlaps = [scene.visual_crossfade_to_next for scene in plan.scenes[:-1]]
        if any(overlaps):
            try:
                graph = visual_crossfade_graph([item['duration'] for item in timeline_scenes], overlaps)
            except ValueError as exc:
                raise RuntimeError(str(exc)) from exc
            blended = folder / 'assembled-crossfade.mp4'
            inputs = [FFMPEG, '-loglevel', 'error', '-y', '-i', str(merged)]
            for scene_clip in scenes: inputs += ['-i', str(scene_clip)]
            run(inputs + ['-filter_complex', graph, '-map', '[outv]', '-map', '0:a',
                          *encoding, '-c:a', 'copy',
                          '-t', str(offset), str(blended)])
            merged = blended
    final = folder / 'episode.mp4'
    # A single-pass loudness adjustment is optional. The final limiter remains
    # active for both modes and avoids the limiter's default makeup gain.
    final_audio_filter = ('loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100,' if normalize_audio else '') + 'alimiter=limit=0.90:level=0:latency=1'
    if music_clips:
        for cue in music_clips:
            if cue['start'] + cue['duration'] > offset + 0.001:
                raise RuntimeError('A music clip extends beyond the measured episode duration')
        inputs = [FFMPEG, '-loglevel', 'error', '-y', '-i', str(merged)]
        has_base = music_source != 'silence'
        base_volume = music_volume
        if music_source == 'novel' and music_path:
            music = (ROOT / music_path).resolve()
            if not music.is_relative_to(ROOT) or not music.is_file(): raise RuntimeError('The selected music file is unavailable')
            inputs += ['-protocol_whitelist', 'file,pipe', '-stream_loop', '-1', '-i', str(music)]
        elif has_base:
            inputs += ['-f', 'lavfi', '-i', 'sine=frequency=110:sample_rate=44100']
            base_volume = music_volume / 6
        for cue in music_clips:
            inputs += ['-protocol_whitelist', 'file,pipe', '-stream_loop', '-1', '-i', cue['path']]
        graph = multitrack_music_filter(music_clips, has_base, base_volume, ducking_ratio, final_audio_filter)
        run(inputs + ['-filter_complex', graph, '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-shortest', str(final)])
    elif music_source == 'novel' and music_path:
        music = (ROOT / music_path).resolve()
        if not music.is_relative_to(ROOT) or not music.is_file(): raise RuntimeError('The selected music file is unavailable')
        mix = music_mix_filter(music_volume, ducking_ratio, final_audio_filter)
        run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(merged), '-protocol_whitelist', 'file,pipe', '-stream_loop', '-1', '-i', str(music), '-filter_complex', mix, '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-shortest', str(final)])
    elif music_source != 'silence':
        # Quiet synthesized ambience is explicitly a mock soundtrack, not licensed music.
        mix = music_mix_filter(music_volume / 6, ducking_ratio, final_audio_filter)
        run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(merged), '-f', 'lavfi', '-i', 'sine=frequency=110:sample_rate=44100', '-filter_complex', mix, '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-shortest', str(final)])
    else:
        run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(merged), '-map', '0:v', '-map', '0:a', '-c:v', 'copy', '-af', final_audio_filter, '-c:a', 'aac', str(final)])
    subtitle_file = folder / 'episode.srt'
    subtitle_file.write_text('\n'.join(subtitles), encoding='utf-8')
    if embed_subtitles and subtitles:
        subtitled = folder / 'episode-subtitled.tmp.mp4'
        run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(final), '-f', 'srt', '-i', str(subtitle_file),
             '-map', '0:v:0', '-map', '0:a:0', '-map', '1:s:0', '-c:v', 'copy', '-c:a', 'copy',
             '-c:s', 'mov_text', '-disposition:s:0', '0', str(subtitled)])
        subtitled.replace(final)
    run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(final), '-vn', '-codec:a', 'libmp3lame', str(folder / 'episode.mp3')])
    # The finalized MP4 already contains AAC; copying avoids a second lossy encode.
    run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(final), '-map', '0:a:0', '-vn', '-c:a', 'copy', str(folder / 'episode.m4a')])
    manifest = {'version':1, 'timing_basis':'measured speech and rendered scene durations', 'video_encoder':video_encoder, 'sound_asset_metadata':sound_metadata, 'music_metadata':music_metadata,
                'duration':offset, 'music_clips':[{key:value for key,value in cue.items() if key != 'path'} for cue in music_clips], 'music':'uploaded' if music_source == 'novel' and music_path else 'none' if music_source == 'silence' else 'synthesized placeholder', 'scenes':timeline_scenes}
    manifest_tmp = folder / 'timeline.tmp.json'
    manifest_tmp.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
    manifest_tmp.replace(folder / 'timeline.json')
    checkpoint(job_id, 'Finalizing', 98)
    with Session() as db:
        # Commit completion only if cancellation has not won the race. SQLite
        # serializes the conditional update with the cancellation write.
        condition = [Job.id == job_id, Job.status == 'running', Job.cancel_requested == 0]
        if _active_lease.get(): condition.append(Job.lease_owner == _active_lease.get())
        published = episode_folder / 'episode.mp4'
        result = db.execute(update(Job).where(*condition)
                            .values(status='completed', stage='Complete', progress=100, output=str(published.relative_to(ROOT)), lease_owner=None, lease_expires=None))
        if result.rowcount != 1:
            db.rollback()
            raise InterruptedError('Cancelled or worker lease lost')
        if folder != episode_folder:
            episode_folder.mkdir(parents=True, exist_ok=True)
            for path in folder.iterdir():
                if path.is_file() and (path.name in ('episode.mp4','episode.mp3','episode.m4a','episode.srt','timeline.json') or (path.name.startswith('scene-') and path.suffix == '.mp4')):
                    path.replace(episode_folder / path.name)
        job = db.get(Job, job_id); chapter = db.get(Chapter, job.chapter_id)
        chapter.status = 'completed' if matches_plan(job, chapter) else 'review'
        db.commit()
def reference_checkpoint(job_id):
    with Session() as db:
        job = db.get(ReferenceGenerationJob, job_id)
        if not job or job.cancel_requested or job.status != 'running':
            raise InterruptedError('Cancelled by user')

def claim_reference():
    with Session() as db:
        candidate = db.scalar(select(ReferenceGenerationJob.id).where(ReferenceGenerationJob.status == 'queued').order_by(ReferenceGenerationJob.id).limit(1))
        if candidate is None: return None
        result = db.execute(update(ReferenceGenerationJob).where(ReferenceGenerationJob.id == candidate, ReferenceGenerationJob.status == 'queued').values(status='running'))
        db.commit()
        return candidate if result.rowcount == 1 else None

def execute_reference(job_id):
    try:
        with Session() as db:
            job = db.get(ReferenceGenerationJob, job_id)
            character = db.get(Character, job.character_id)
            if not character: raise RuntimeError('Character no longer exists')
            novel_id, character_id, prompt = character.novel_id, character.id, job.prompt
            settings = ImageSettings.model_validate_json(job.image_config).model_copy(update={'seed_variant':job_id})
        if settings.provider not in ('mock', 'comfyui', 'runpod'):
            raise RuntimeError('Reference generation is unavailable for this provider')
        reference_checkpoint(job_id)
        cache = ROOT / 'cache'; cache.mkdir(exist_ok=True)
        key = hashlib.sha256(('reference-sheet-v1:' + settings.cache_key(prompt)).encode()).hexdigest()
        generated = cache / (key + '.png')
        pending = cache / (key + '.reference.pending')
        with cache_lock(generated, lambda: reference_checkpoint(job_id)):
            if not generated.exists() and not generated.is_symlink():
                try: ensure_missing_cache_may_be_created(generated, 'reference')
                except ValueError as exc: raise RuntimeError(str(exc)) from exc
                if settings.provider == 'comfyui':
                    if pending.exists() or pending.is_symlink():
                        raise RuntimeError('The previous reference submission may still have run. Check ComfyUI, then create a new reference job if needed.')
                temporary = cache / (key + '.tmp.png')
                try:
                    with provider_slot('comfyui' if settings.provider == 'comfyui' else 'image', lambda: reference_checkpoint(job_id)):
                        if settings.provider == 'comfyui':
                            reference_checkpoint(job_id)
                            with pending.open('x',encoding='utf-8') as marker:
                                marker.write('Submission outcome may be unknown; do not automatically resubmit.\n')
                        with provider_failure_boundary('image'):
                            if settings.provider == 'runpod':
                                with Session() as db:
                                    db.execute(text('BEGIN IMMEDIATE'))
                                    attempt=db.get(PaidReferenceAttempt,job_id)
                                    current=db.get(ReferenceGenerationJob,job_id)
                                    if not attempt or not current or current.status!='running' or current.cancel_requested:
                                        raise RuntimeError('Paid reference authorization is unavailable or cancelled')
                                    remote_id=attempt.remote_id
                                    if not remote_id:
                                        if attempt.submission_started: raise PaidReferenceSubmissionUncertain('The prior RunPod submission may have succeeded. Check RunPod before starting a new reference job.')
                                        if not paid_generation_enabled(): raise RuntimeError('Paid generation is disabled')
                                        if monthly_reserved(db)>min(configured_monthly_limit(),attempt.monthly_limit_micros): raise RuntimeError('Monthly budget no longer permits this reference')
                                        attempt.submission_started=1
                                        db.commit()
                                def submitted(identifier):
                                    with Session() as db:
                                        attempt=db.get(PaidReferenceAttempt,job_id)
                                        if not attempt or attempt.remote_id: raise RuntimeError('RunPod reference submission state changed')
                                        attempt.remote_id=identifier
                                        db.commit()
                                image_provider(settings).generate(prompt,temporary,lambda: reference_checkpoint(job_id),remote_id=remote_id,on_submitted=submitted)
                            else:
                                image_provider(settings).generate(prompt, temporary, lambda: reference_checkpoint(job_id))
                    reference_checkpoint(job_id)
                    temporary.replace(generated)
                finally:
                    temporary.unlink(missing_ok=True)
            try: ensure_cache_integrity(generated, 'reference', lambda: reference_checkpoint(job_id))
            except ValueError as exc: raise RuntimeError(str(exc)) from exc
            if settings.provider == 'comfyui': pending.unlink(missing_ok=True)
            # Hold the lock while copying and confirm the copied bytes match the baseline.
            with generated.open('rb') as source:
                content = source.read(25 * 1024 * 1024 + 1)
            if len(content) > 25 * 1024 * 1024:
                raise RuntimeError('Cached reference exceeds the size limit')
            with generated.with_name(generated.name + '.sha256').open('r', encoding='ascii') as source:
                expected = source.read(66)
            if expected != hashlib.sha256(content).hexdigest() + '\n':
                raise RuntimeError('Cached reference changed; select a new character reference generation job')
        reference_checkpoint(job_id)
        digest = hashlib.sha256(content).hexdigest()
        folder = ROOT / 'novels' / str(novel_id) / 'illustrations'; folder.mkdir(parents=True, exist_ok=True)
        target = folder / (digest + '.png')
        if target.is_symlink():
            raise RuntimeError('Stored reference illustration is unavailable or changed; review the illustration storage')
        if not target.exists():
            import tempfile
            with tempfile.NamedTemporaryFile(dir=folder, suffix='.tmp', delete=False) as tmp:
                temp = Path(tmp.name); tmp.write(content)
            try: temp.replace(target)
            finally: temp.unlink(missing_ok=True)
        if target.is_symlink():
            raise RuntimeError('Stored reference illustration is unavailable or changed; review the illustration storage')
        with target.open('rb') as source: existing = source.read(25 * 1024 * 1024 + 1)
        if len(existing) > 25 * 1024 * 1024 or hashlib.sha256(existing).hexdigest() != digest:
            raise RuntimeError('Stored reference illustration is unavailable or changed; review the illustration storage')
        provenance = {'provider':settings.provider, 'workflow':'comfyui-text2image-v1' if settings.provider in ('comfyui','runpod') else 'mock-placeholder',
                      'model':settings.checkpoint, 'model_revision':settings.model_revision, 'prompt':prompt,
                      'seed':comfy_seed(prompt, settings.seed_variant) if settings.provider in ('comfyui','runpod') else None,
                      'seed_variant':settings.seed_variant, 'width':settings.width, 'height':settings.height, 'steps':settings.steps,
                      'sha256':digest}
        with Session() as db:
            result = db.execute(update(ReferenceGenerationJob).where(ReferenceGenerationJob.id == job_id, ReferenceGenerationJob.status == 'running', ReferenceGenerationJob.cancel_requested == 0).values(status='finalizing'))
            if not result.rowcount: db.rollback(); raise InterruptedError('Cancelled by user')
            asset = ImageAsset(novel_id=novel_id, name='Generated reference candidate', path=str(target.relative_to(ROOT)))
            db.add(asset); db.flush()
            item = CharacterReferenceItem(character_id=character_id, image_asset_id=asset.id, label='Generated reference sheet candidate', approved=0, generation_json=json.dumps(provenance))
            db.add(item); db.flush()
            job = db.get(ReferenceGenerationJob, job_id); job.status='completed'; job.reference_id=item.id
            db.commit()
    except Exception as exc:
        logging.error('reference job %s failed: %s', job_id, type(exc).__name__)
        with Session() as db:
            status='cancelled' if isinstance(exc, InterruptedError) else 'failed'
            selected_status=case((ReferenceGenerationJob.cancel_requested != 0, 'cancelled'), else_=status)
            db.execute(update(ReferenceGenerationJob).where(ReferenceGenerationJob.id==job_id,
                ReferenceGenerationJob.status.in_(['running','finalizing'])).values(status=selected_status,error=public_job_error(exc)))
            db.commit()

def claim(owner=None):
    with Session() as db:
        # Atomic conditional update prevents multiple workers from claiming the same job.
        candidate = db.scalar(select(Job.id).where(Job.status == 'queued').order_by(Job.id).limit(1))
        if candidate is None: return None
        now=datetime.now(timezone.utc).replace(tzinfo=None)
        expired=db.execute(update(Job).where(Job.id==candidate,Job.status=='queued',Job.approval_expires_at.is_not(None),Job.approval_expires_at<=now).values(status='failed',stage='failed',error='Production approval expired before the job started'))
        if expired.rowcount:
            job=db.get(Job,candidate);chapter=db.get(Chapter,job.chapter_id)
            occurrence=db.scalar(select(RecurringOccurrence).where(RecurringOccurrence.job_id==job.id))
            series=db.get(RecurringSeries,occurrence.series_id) if occurrence else None
            if series and series.status in ('active','paused','exhausted'):
                series.status='expired'
            if chapter and matches_plan(job,chapter): chapter.status='failed'
            db.commit();return None
        result = db.execute(update(Job).where(Job.id == candidate, Job.status == 'queued').values(status='running', stage='Starting', lease_owner=owner, lease_heartbeat=now if owner else None, lease_expires=now+timedelta(seconds=60) if owner else None, attempt_count=Job.attempt_count+1))
        if result.rowcount == 1:
            job = db.get(Job, candidate); chapter = db.get(Chapter, job.chapter_id)
            if matches_plan(job, chapter): chapter.status = 'producing'
        db.commit(); return candidate if result.rowcount == 1 else None
def heartbeat(job_id, owner, stop):
    while not stop.wait(5):
        try:
            now=datetime.now(timezone.utc).replace(tzinfo=None)
            with Session() as db:
                result=db.execute(update(Job).where(Job.id==job_id,Job.status=='running',Job.lease_owner==owner)
                    .values(lease_heartbeat=now,lease_expires=now+timedelta(seconds=60)))
                db.commit()
                if not result.rowcount: return
        except Exception as exc:
            logging.error('worker heartbeat failed for job %s: %s',job_id,type(exc).__name__)

def execute(job_id, owner=None):
    token = _active_job.set(job_id)
    lease_token = _active_lease.set(owner)
    stop=threading.Event()
    heartbeat_thread=threading.Thread(target=heartbeat,args=(job_id,owner,stop),daemon=True) if owner else None
    if heartbeat_thread: heartbeat_thread.start()
    logging.info(json.dumps({'event':'job_started','job_id':job_id,'lease':bool(owner)}))
    try:
        produce(job_id)
        logging.info(json.dumps({'event':'job_completed','job_id':job_id}))
    except Exception as exc:
        logging.error(json.dumps({'event':'job_failed','job_id':job_id,'error_type':type(exc).__name__}))
        with Session() as db:
            # A late error must not overwrite a completed or externally cancelled job.
            job = db.get(Job, job_id)
            if job and job.status == 'running' and (not owner or job.lease_owner == owner):
                status = 'cancelled' if isinstance(exc, InterruptedError) else 'failed'
                selected_status = case((Job.cancel_requested != 0, 'cancelled'), else_=status)
                condition = [Job.id == job_id, Job.status == 'running']
                if owner: condition.append(Job.lease_owner == owner)
                changed = db.execute(update(Job).where(*condition)
                    .values(status=selected_status, error=public_job_error(exc), stage=selected_status, lease_owner=None, lease_expires=None))
                if changed.rowcount:
                    db.refresh(job)
                    chapter = db.get(Chapter, job.chapter_id)
                    if chapter: chapter.status = job.status if matches_plan(job, chapter) else 'review'
                db.commit()
    finally:
        stop.set()
        if heartbeat_thread: heartbeat_thread.join(timeout=10)
        if owner: cleanup_render_attempt(ROOT, job_id, owner)
        _active_lease.reset(lease_token)
        _active_job.reset(token)
def recover_interrupted_jobs():
    """Recover abandoned work without discarding a persisted cancellation."""
    with Session() as db:
        # Serialize the read/transition with API cancellation requests.
        db.execute(text('BEGIN IMMEDIATE'))
        for job in db.scalars(select(Job).where(Job.status == 'running')):
            chapter = db.get(Chapter, job.chapter_id)
            if job.cancel_requested:
                job.status = 'cancelled'; job.stage = 'cancelled'; job.error = 'Cancelled by user'
            else:
                job.status = 'queued'; job.stage = 'Recovered after restart'; job.error = None
            job.progress = 0
            job.lease_owner=None;job.lease_expires=None
            if chapter:
                chapter.status = job.status if matches_plan(job, chapter) else 'review'
        for reference_job in db.scalars(select(ReferenceGenerationJob).where(ReferenceGenerationJob.status.in_(['running','finalizing']))):
            reference_job.status = 'cancelled' if reference_job.cancel_requested else 'queued'
            reference_job.error = 'Cancelled by user' if reference_job.cancel_requested else None
        for transcription in db.scalars(select(VideoTranscription).where(VideoTranscription.status=='running')):
            transcription.status='queued';transcription.error=None
        db.commit()

def promote_due_jobs(now=None):
    """Atomically promote due schedules when no other job owns their chapter."""
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    if now.tzinfo is not None: now=now.astimezone(timezone.utc).replace(tzinfo=None)
    promoted = 0
    with Session() as db:
        # Serialize decisions with queue creation, cancellation and other schedulers.
        db.execute(text('BEGIN IMMEDIATE'))
        active = aliased(Job)
        chapter_busy = exists(select(active.id).where(active.chapter_id==Job.chapter_id,active.status.in_(['queued','running'])))
        # Approval expiry is independent of the scheduled start and other jobs.
        # Otherwise a busy chapter (or a paused schedule) can retain an expired
        # authorization indefinitely and misleadingly remain scheduled.
        expired = list(db.scalars(select(Job).where(
            Job.status.in_(['scheduled','paused']), Job.approval_expires_at.is_not(None),
            Job.approval_expires_at<=now).order_by(Job.approval_expires_at,Job.id).limit(100)))
        for job in expired:
            job.status='failed';job.stage='failed';job.error='Production approval expired before the scheduled job started'
            occurrence = db.scalar(select(RecurringOccurrence).where(RecurringOccurrence.job_id == job.id))
            if occurrence:
                series = db.get(RecurringSeries, occurrence.series_id)
                if series and series.status in ('active', 'paused'): series.status = 'expired'
            busy=db.scalar(select(Job.id).where(Job.chapter_id==job.chapter_id,Job.status.in_(['queued','running'])).limit(1))
            chapter=db.get(Chapter,job.chapter_id)
            if not busy and chapter and matches_plan(job,chapter): chapter.status='failed'
        db.flush()
        due = list(db.scalars(select(Job).where(Job.status=='scheduled',Job.scheduled_at<=now,~chapter_busy).order_by(Job.scheduled_at,Job.id).limit(100)))
        def fail_schedule(job, message):
            job.status='failed';job.stage='failed';job.error=message
            occurrence=db.scalar(select(RecurringOccurrence).where(RecurringOccurrence.job_id==job.id))
            if occurrence:
                series=db.get(RecurringSeries,occurrence.series_id)
                if series and series.status in ('active','paused'): series.status='failed'
            chapter=db.get(Chapter,job.chapter_id)
            if chapter and matches_plan(job,chapter): chapter.status='failed'
        for job in due:
            if db.scalar(select(Job.id).where(Job.chapter_id==job.chapter_id,Job.status.in_(['queued','running'])).limit(1)):
                continue
            try: settings=ImageSettings.model_validate_json(job.image_config) if job.image_config else ImageSettings()
            except ValueError:
                fail_schedule(job, 'Scheduled job has invalid saved image settings')
                continue
            if settings.provider in ('openai','runpod') and not paid_generation_enabled():
                fail_schedule(job, 'Paid generation is disabled; scheduled job was not started')
                continue
            occurrence = db.scalar(select(RecurringOccurrence).where(RecurringOccurrence.job_id == job.id))
            if occurrence:
                series = db.get(RecurringSeries, occurrence.series_id)
                # A series can be cancelled or paused while an old occurrence
                # survives due to a crash or legacy state. Never promote it.
                if not series or series.status != 'active':
                    if series and series.status == 'paused':
                        job.status='paused'; job.stage='Paused'
                    else:
                        job.status='cancelled'; job.stage='cancelled'
                        job.error='Recurring series is no longer active'
                        chapter=db.get(Chapter,job.chapter_id)
                        if chapter and matches_plan(job,chapter): chapter.status='cancelled'
                    continue
                template = db.get(Job, series.template_job_id) if series else None
                try:
                    validate_occurrence_snapshot(job, template)
                except ValueError:
                    fail_schedule(job, 'Recurring template snapshot is incomplete or invalid; schedule a new series')
                    continue
            job.status='queued';job.stage='Queued from schedule';job.error=None
            advance_series(db, job, now)
            chapter=db.get(Chapter,job.chapter_id)
            if chapter and matches_plan(job,chapter): chapter.status='queued'
            db.flush();promoted+=1
        db.commit()
    if promoted: logging.info(json.dumps({'event':'scheduled_jobs_promoted','count':promoted}))
    return promoted

def main():
    # Recovery may only begin after excluding all other live workers. Claiming
    # individual jobs atomically is not enough: startup recovery resets running jobs.
    with exclusive_worker(ROOT):
        try: concurrency=int(os.environ.get('NOVELSTUDIO_WORKER_CONCURRENCY','1'))
        except ValueError as exc: raise RuntimeError('Worker concurrency must be an integer from 1 to 4') from exc
        if not 1<=concurrency<=4: raise RuntimeError('Worker concurrency must be between 1 and 4')
        cleanup_abandoned_input_copies(ROOT)
        cleanup_abandoned_render_attempts(ROOT)
        logging.info('worker started; recovering interrupted jobs (single supervisor)')
        recover_interrupted_jobs()
        from ..services.autopilot.production import claim as claim_autopilot, step as step_autopilot, recover as recover_autopilot, wake_waiting as wake_autopilot
        recover_autopilot()
        with ThreadPoolExecutor(max_workers=concurrency,thread_name_prefix='novelstudio') as pool:
            active=set()
            while True:
                done={future for future in active if future.done()}
                for future in done:
                    try: future.result()
                    except Exception as exc: logging.error('worker task failed unexpectedly: %s',type(exc).__name__)
                active-=done
                promote_due_jobs()
                wake_autopilot()
                while len(active)<concurrency:
                    owner=uuid.uuid4().hex
                    job_id=claim(owner)
                    if job_id:
                        active.add(pool.submit(execute,job_id,owner));continue
                    reference_id=claim_reference()
                    if reference_id:
                        active.add(pool.submit(execute_reference,reference_id));continue
                    transcription_id=claim_transcription()
                    if transcription_id:
                        active.add(pool.submit(execute_transcription,transcription_id));continue
                    autopilot_id=claim_autopilot()
                    if autopilot_id:
                        active.add(pool.submit(step_autopilot,autopilot_id));continue
                    break
                if active: wait(active,timeout=1,return_when=FIRST_COMPLETED)
                else: time.sleep(1)
if __name__ == '__main__': main()
