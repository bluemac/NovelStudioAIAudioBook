import hashlib
from contextvars import ContextVar
import json
import logging
import os
import subprocess
import time
from pathlib import Path
from sqlalchemy import select, update
from ..database.db import ROOT, Session
from ..models import Chapter, Character, Job, Novel
from ..providers import media
from ..providers.image import ImageSettings, image_provider
from ..schemas import Plan
from .state import matches_plan
from ..services.costing.budget import reserve_image_attempt, record_provider_usage, paid_generation_enabled, reserve_or_resume_runpod, record_runpod_submission
from ..services.animation import camera_filter, transition_filter, visual_crossfade_graph
from ..services.sound_synthesis import synthesize_sound
from ..services.audio_mixing import music_mix_filter

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
FFMPEG = os.environ.get('FFMPEG', 'ffmpeg')
FFPROBE = os.environ.get('FFPROBE', 'ffprobe')
_active_job: ContextVar[int | None] = ContextVar('active_job', default=None)

def run(args):
    """Run a media command while allowing a running job to be cancelled."""
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        while True:
            try:
                _, stderr = process.communicate(timeout=1)
                break
            except subprocess.TimeoutExpired:
                job_id = _active_job.get()
                if job_id is not None:
                    with Session() as db:
                        job = db.get(Job, job_id)
                        if job is None or job.cancel_requested:
                            raise InterruptedError('Cancelled by user')
        if process.returncode: raise RuntimeError(stderr[-2000:])
    finally:
        # Also stop the child if the database check itself fails. Otherwise an
        # exceptional exit could leave a long render running in the background.
        if process.poll() is None:
            process.terminate()
            try: process.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill(); process.communicate()
def duration(path):
    p = subprocess.run([FFPROBE, '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', str(path)], capture_output=True, text=True, check=True)
    return float(p.stdout.strip())
def subtitle_text(text):
    # SRT uses blank lines and arrows as structure. Flatten arbitrary source
    # text so a novel cannot inject or split cues, and escape display markup.
    import html
    cleaned = ' '.join(''.join(ch if ch.isprintable() else ' ' for ch in text).split())
    return html.escape(cleaned.replace('-->', '→'), quote=False)

def stamp(seconds):
    ms = round(seconds * 1000); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'
def checkpoint(job_id, stage, progress):
    with Session() as db:
        job = db.get(Job, job_id)
        if job.cancel_requested: raise InterruptedError('Cancelled by user')
        job.stage = stage; job.progress = progress; db.commit()
def produce(job_id):
    with Session() as db:
        job = db.get(Job, job_id); chapter = db.get(Chapter, job.chapter_id); novel = db.get(Novel, chapter.novel_id)
        plan = Plan.model_validate_json(job.plan_snapshot or chapter.plan)
        voices = json.loads(job.voices_snapshot) if job.voices_snapshot else {c.name: c.voice_id for c in db.scalars(select(Character).where(Character.novel_id == novel.id))}
        # Pre-migration jobs have no rate snapshot and keep the original 1x behavior.
        voice_rates = json.loads(job.voice_rates_snapshot) if job.voice_rates_snapshot else {}
        # Existing jobs created before this migration remain on the original mock provider.
        settings = ImageSettings.model_validate_json(job.image_config) if job.image_config else ImageSettings()
        dimensions = {'preview': (640, 360), '720p': (1280, 720), '1080p': (1920, 1080), '4k': (3840, 2160)}
        music_path = job.music_path
        music_volume = job.music_volume
        ducking_ratio = job.ducking_ratio
        narrator_volume = job.narrator_volume
        embed_subtitles = bool(job.embed_subtitles)
        normalize_audio = bool(job.normalize_audio)
        regenerated = set(json.loads(job.regenerate_images or '[]'))
        regenerated_speech = {(item['scene'], item['segment']) for item in json.loads(job.regenerate_speech or '[]')}
        sound_paths = json.loads(job.sound_snapshot or '{}')
        regenerated_sounds = json.loads(job.regenerated_sounds or '{}')
        novel_id = novel.id
        image_paths = json.loads(job.image_assets_snapshot or '{}')
        preset, crf = {'fast': ('ultrafast', '23'), 'balanced': ('veryfast', '21'), 'high': ('medium', '18')}[job.render_quality]
        width, height = dimensions[job.resolution]
        if job.aspect_ratio == '9:16': width, height = height, width
        if any(index < 0 or index >= len(plan.scenes) for index in regenerated):
            raise RuntimeError('An image regeneration selection is outside the saved plan')
    if settings.provider in ('openai', 'runpod') and not paid_generation_enabled():
        raise RuntimeError('Paid image generation is disabled because a strict provider invoice cap cannot be guaranteed')
    folder = ROOT / 'episodes' / str(job_id); folder.mkdir(parents=True, exist_ok=True)
    cache = ROOT / 'cache'; cache.mkdir(exist_ok=True)
    scenes = []; subtitles = []; timeline_scenes = []; offset = 0.0; sub_no = 0
    for si, scene in enumerate(plan.scenes):
        checkpoint(job_id, f'Generating scene {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))
        audio = []; scene_subtitles = []; scene_offset = 0.0
        def append_silence(seconds):
            nonlocal scene_offset
            silence_key = hashlib.sha256(f'silence-v1:{seconds:.6f}'.encode()).hexdigest()
            silence = cache / (silence_key + '.wav')
            if not silence.exists():
                tmp_silence = cache / (silence_key + '.tmp.wav')
                run([FFMPEG, '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo',
                     '-t', str(seconds), '-c:a', 'pcm_s16le', str(tmp_silence)])
                tmp_silence.replace(silence)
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
            speech_key = ['speech-v2', voice, segment.emotion, segment.text]
            if speed != 1.0: speech_key.extend(['speed', speed])
            if (si, segment_index) in regenerated_speech:
                speech_key.extend(['regenerate', job_id, si, segment_index])
            key = hashlib.sha256(json.dumps(speech_key, ensure_ascii=False).encode()).hexdigest()
            wav = cache / (key + '.wav')
            if not wav.exists():
                tmp = cache / (key + '.tmp.wav'); media.speech(segment.text, voice, tmp, segment.emotion, speed); tmp.replace(wav)
            # Normalize every segment before concatenation; local voices can have
            # different sample rates and channel layouts across providers.
            gain = (narrator_volume if segment.speaker == 'Narrator' else 1.0) * segment.volume
            normal_key = f'pcm-v1:{key}' if gain == 1.0 else f'pcm-v2:{key}:gain:{gain}'
            normalized = cache / (hashlib.sha256(normal_key.encode()).hexdigest() + '.wav')
            if not normalized.exists():
                tmp_normalized = normalized.with_suffix('.tmp.wav')
                command = [FFMPEG, '-loglevel', 'error', '-y', '-i', str(wav), '-ar', '44100', '-ac', '2']
                if gain != 1.0: command += ['-af', f'volume={gain},alimiter=limit=0.95:level=0:latency=1']
                run(command + ['-c:a', 'pcm_s16le', str(tmp_normalized)])
                tmp_normalized.replace(normalized)
            d = duration(normalized); audio.append(normalized)
            scene_subtitles.append((scene_offset, scene_offset + d, segment.text))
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
            key = scene_settings.cache_key(scene.visual_prompt)
            pic = cache / (key + '.png')
            if not pic.exists():
                tmp = cache / (key + '.tmp.png')
                check = lambda: checkpoint(job_id, f'Generating image {si+1} of {len(plan.scenes)}', 5 + int(75 * si / len(plan.scenes)))
                if settings.provider == 'runpod':
                    intent_id, reservation_id, remote_id = reserve_or_resume_runpod(job_id, key, settings.price_micros)
                    usage = image_provider(scene_settings).generate(scene.visual_prompt, tmp, check, remote_id=remote_id,
                        on_submitted=lambda remote: record_runpod_submission(intent_id, remote))
                else:
                    reservation_id = reserve_image_attempt(job_id, settings.price_micros, settings.provider)
                    usage = image_provider(scene_settings).generate(scene.visual_prompt, tmp, check)
                record_provider_usage(reservation_id, usage)
                tmp.replace(pic)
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
        if scene.sound_cues:
            inputs = [FFMPEG, '-loglevel', 'error', '-y', '-i', str(scene_audio)]
            filters = []
            for cue_index, cue in enumerate(scene.sound_cues):
                if cue.offset >= d:
                    raise RuntimeError(f'Scene {si + 1} sound cue {cue_index + 1} starts at {cue.offset:.2f}s, outside the measured scene duration ({d:.2f}s)')
                recipe = regenerated_sounds.get(str(cue.id))
                if recipe:
                    # Job-specific deterministic variants are cached across retries.
                    key = f'{job_id}:{cue.id}:{recipe["seed"]}'.encode()
                    variant_seed = int(hashlib.sha256(key).hexdigest()[:8], 16) % 2147483648
                    if variant_seed == recipe['seed']: variant_seed = (variant_seed + 1) % 2147483648
                    relative, _ = synthesize_sound(novel_id, recipe['kind'], recipe['duration'], variant_seed, recipe.get('algorithm', 'procedural-v2'))
                else:
                    relative = sound_paths.get(str(cue.asset_id))
                path = (ROOT / relative).resolve() if relative else None
                if not path or not path.is_relative_to(ROOT) or not path.is_file():
                    raise RuntimeError('A sound effect in the saved job is unavailable')
                inputs += ['-protocol_whitelist', 'file,pipe', '-i', str(path)]
                delay = round(cue.offset * 1000)
                cue_filters = ['aresample=44100', 'aformat=channel_layouts=stereo', f'volume={cue.volume}']
                if cue.fade_in or cue.fade_out:
                    available = min(duration(path), d - cue.offset)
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
        if 'particles' in scene.visual_effects:
            particles = cache / 'particles-v1.png'
            if not particles.exists():
                temp_particles = cache / 'particles-v1.tmp.png'; media.particle_overlay(temp_particles); temp_particles.replace(particles)
            filters = (f"[0:v]{camera_filter(scene.camera, width, height, d)}[base];"
                       f"[1:v]scale={width}:{height},format=rgba,split=2[p1][p2];"
                       "[base][p1]overlay=x=0:y='-mod(t*12,H)':shortest=1[v1];"
                       f"[v1][p2]overlay=x=0:y='H-mod(t*12,H)':shortest=1[composite];[composite]{transition_filter(scene.transition, d)}[v]")
            run([FFMPEG, '-loglevel', 'error', '-y', '-loop', '1', '-framerate', '24', '-i', str(pic),
                 '-loop', '1', '-framerate', '24', '-i', str(particles), '-i', str(scene_audio),
                 '-filter_complex', filters, '-map', '[v]', '-map', '2:a', '-t', str(d),
                 '-c:v', 'libx264', '-preset', preset, '-crf', crf, '-c:a', 'aac', '-b:a', '128k', '-shortest', str(clip)])
        else:
            run([FFMPEG, '-loglevel', 'error', '-y', '-loop', '1', '-framerate', '24', '-i', str(pic), '-i', str(scene_audio), '-vf', camera_filter(scene.camera, width, height, d) + ',' + transition_filter(scene.transition, d), '-t', str(d), '-c:v', 'libx264', '-preset', preset, '-crf', crf, '-c:a', 'aac', '-b:a', '128k', '-shortest', str(clip)])
        # Concatenated container durations include codec/frame padding. Base the next
        # scene's subtitles on those measured durations rather than raw speech totals.
        clip_duration = duration(clip)
        for start, end, spoken_text in scene_subtitles:
            end = min(end, clip_duration)
            if end <= start: continue
            sub_no += 1
            subtitles.append(f'{sub_no}\n{stamp(offset+start)} --> {stamp(offset+end)}\n{subtitle_text(spoken_text)}\n')
        timeline_scenes.append({'index':si, 'id':scene.id, 'description':scene.description,
            'start':offset, 'duration':clip_duration,
            'speech':[{'id':str(segment.id), 'index':index, 'kind':segment.kind, 'speaker':segment.speaker,
                       'start':offset + start, 'end':offset + min(end, clip_duration)}
                      for index, (segment, (start, end, _)) in enumerate(zip(scene.segments, scene_subtitles))
                      if start < clip_duration],
            'sound_cues':[{'id':str(cue.id), 'index':index, 'asset_id':cue.asset_id, 'start':offset + cue.offset, 'volume':cue.volume, 'fade_in':cue.fade_in, 'fade_out':cue.fade_out,
                           'regenerated':str(cue.id) in regenerated_sounds}
                          for index, cue in enumerate(scene.sound_cues)]})
        offset += clip_duration
        scenes.append(clip)
    checkpoint(job_id, 'Rendering episode', 85)
    listing = folder / 'scenes.txt'
    listing.write_text(''.join("file '" + str(p).replace("'", "'\\''") + "'\n" for p in scenes))
    merged = folder / 'assembled.mp4'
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
                      '-c:v', 'libx264', '-preset', preset, '-crf', crf, '-c:a', 'copy',
                      '-t', str(offset), str(blended)])
        merged = blended
    final = folder / 'episode.mp4'
    # A single-pass loudness adjustment is optional. The final limiter remains
    # active for both modes and avoids the limiter's default makeup gain.
    final_audio_filter = ('loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100,' if normalize_audio else '') + 'alimiter=limit=0.90:level=0:latency=1'
    if music_path:
        music = (ROOT / music_path).resolve()
        if not music.is_relative_to(ROOT) or not music.is_file(): raise RuntimeError('The selected music file is unavailable')
        mix = music_mix_filter(music_volume, ducking_ratio, final_audio_filter)
        run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(merged), '-protocol_whitelist', 'file,pipe', '-stream_loop', '-1', '-i', str(music), '-filter_complex', mix, '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-shortest', str(final)])
    else:
        # Quiet synthesized ambience is explicitly a mock soundtrack, not licensed music.
        run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(merged), '-f', 'lavfi', '-i', 'sine=frequency=110:sample_rate=44100', '-filter_complex', f'[1:a]volume={music_volume/6}[m];[0:a][m]amix=inputs=2:duration=first:normalize=0,{final_audio_filter}[a]', '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-shortest', str(final)])
    subtitle_file = folder / 'episode.srt'
    subtitle_file.write_text('\n'.join(subtitles), encoding='utf-8')
    if embed_subtitles and subtitles:
        subtitled = folder / 'episode-subtitled.tmp.mp4'
        run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(final), '-f', 'srt', '-i', str(subtitle_file),
             '-map', '0:v:0', '-map', '0:a:0', '-map', '1:s:0', '-c:v', 'copy', '-c:a', 'copy',
             '-c:s', 'mov_text', '-disposition:s:0', '0', str(subtitled)])
        subtitled.replace(final)
    run([FFMPEG, '-loglevel', 'error', '-y', '-i', str(final), '-vn', '-codec:a', 'libmp3lame', str(folder / 'episode.mp3')])
    manifest = {'version':1, 'timing_basis':'measured speech and rendered scene durations',
                'duration':offset, 'music':'uploaded' if music_path else 'synthesized placeholder', 'scenes':timeline_scenes}
    manifest_tmp = folder / 'timeline.tmp.json'
    manifest_tmp.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
    manifest_tmp.replace(folder / 'timeline.json')
    checkpoint(job_id, 'Finalizing', 98)
    with Session() as db:
        # Commit completion only if cancellation has not won the race. SQLite
        # serializes the conditional update with the cancellation write.
        result = db.execute(update(Job).where(Job.id == job_id, Job.status == 'running', Job.cancel_requested == 0)
                            .values(status='completed', stage='Complete', progress=100, output=str(final.relative_to(ROOT))))
        if result.rowcount != 1:
            db.rollback()
            raise InterruptedError('Cancelled by user')
        job = db.get(Job, job_id); chapter = db.get(Chapter, job.chapter_id)
        chapter.status = 'completed' if matches_plan(job, chapter) else 'review'
        db.commit()
def claim():
    with Session() as db:
        # Atomic conditional update prevents multiple workers from claiming the same job.
        candidate = db.scalar(select(Job.id).where(Job.status == 'queued').order_by(Job.id).limit(1))
        if candidate is None: return None
        result = db.execute(update(Job).where(Job.id == candidate, Job.status == 'queued').values(status='running', stage='Starting'))
        if result.rowcount == 1:
            job = db.get(Job, candidate); chapter = db.get(Chapter, job.chapter_id)
            if matches_plan(job, chapter): chapter.status = 'producing'
        db.commit(); return candidate if result.rowcount == 1 else None
def execute(job_id):
    token = _active_job.set(job_id)
    try: produce(job_id)
    except Exception as exc:
        logging.exception('job %s failed', job_id)
        with Session() as db:
            job = db.get(Job, job_id); job.status = 'cancelled' if isinstance(exc, InterruptedError) else 'failed'; job.error = str(exc); job.stage = job.status
            chapter = db.get(Chapter, job.chapter_id)
            chapter.status = job.status if matches_plan(job, chapter) else 'review'
            db.commit()
    finally:
        _active_job.reset(token)
def recover_interrupted_jobs():
    """Recover abandoned work without discarding a persisted cancellation."""
    with Session() as db:
        for job in db.scalars(select(Job).where(Job.status == 'running')):
            chapter = db.get(Chapter, job.chapter_id)
            if job.cancel_requested:
                job.status = 'cancelled'; job.stage = 'cancelled'; job.error = 'Cancelled by user'
            else:
                job.status = 'queued'; job.stage = 'Recovered after restart'; job.error = None
            job.progress = 0
            if chapter:
                chapter.status = job.status if matches_plan(job, chapter) else 'review'
        db.commit()

def main():
    logging.info('worker started; recovering interrupted jobs (single worker only)')
    recover_interrupted_jobs()
    while True:
        job_id = claim()
        if job_id: execute(job_id)
        else: time.sleep(1)
if __name__ == '__main__': main()
