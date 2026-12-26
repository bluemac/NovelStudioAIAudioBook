"""Non-binding per-segment voice estimates; no provider calls are made here."""
import os
from sqlalchemy import select
from ...models import Character
from ...providers.elevenlabs_voice import ElevenLabsSettings, resolve_voice_id as resolve_elevenlabs
from ...providers.runpod_voice import RunpodVoiceSettings, resolve_voice_id as resolve_runpod
from ...providers.voice import VoiceSettings, configured_voice_settings


def paid_voice_quote(plan, voices: dict[str, str], rates: dict[str, float], default: VoiceSettings,
                     overrides: dict[str, VoiceSettings]) -> dict:
    """Estimate every paid segment, including potential cache hits, conservatively."""
    entries = []
    total = 0
    for scene in plan.scenes:
        for segment in scene.segments:
            settings = overrides.get(segment.speaker, default)
            if settings.provider not in ('elevenlabs','runpod_voice','openai_realtime'):
                continue
            voice = voices.get(segment.speaker, 'en-us')
            speed = rates.get(segment.speaker, 1.0)
            if settings.provider == 'elevenlabs':
                if not resolve_elevenlabs(voice, settings.elevenlabs_voice_map): raise ValueError('A speaker has no ElevenLabs voice mapping')
                if not 0.7 <= speed <= 1.2: raise ValueError('ElevenLabs speech speed must be between 0.7 and 1.2')
                pricing = ElevenLabsSettings(model=settings.elevenlabs_model, voice_map=settings.elevenlabs_voice_map,
                    micros_per_1000_characters=settings.elevenlabs_micros_per_1000_characters)
            elif settings.provider == 'runpod_voice':
                if not resolve_runpod(voice, settings.runpod_voice_map): raise ValueError('A speaker has no RunPod voice mapping')
                if not 0.65 <= speed <= 1.5: raise ValueError('RunPod speech speed must be between 0.65 and 1.5')
                pricing = RunpodVoiceSettings(voice_map=settings.runpod_voice_map,
                    micros_per_1000_characters=settings.runpod_micros_per_1000_characters)
            else:
                from ...providers.openai_realtime_speech import OpenAIRealtimeSettings, resolve_voice_id
                pricing=OpenAIRealtimeSettings(voice_map=settings.openai_realtime_voice_map,max_cost_micros=settings.openai_realtime_max_cost_micros)
                if not resolve_voice_id(voice,pricing.voice_map) or not 0.65<=speed<=1.5:raise ValueError('OpenAI voice mapping or speed is invalid')
            amount = pricing.estimate_segment_micros(segment.text)
            total += amount
            if total > 1_000_000_000_000: raise ValueError('Voice estimate is too large')
            entries.append({'segment_id':str(segment.id), 'estimate_micros':amount})
    return {'segments':entries, 'estimated_micros':total}


def paid_voice_quote_for_chapter(db, chapter, plan, preferences) -> tuple[dict, dict | None]:
    """Build a non-secret quote and binding from the selected speaking voices."""
    speakers = {segment.speaker for scene in plan.scenes for segment in scene.segments}
    characters = list(db.scalars(select(Character).where(Character.novel_id == chapter.novel_id)))
    selected = [character for character in characters if character.name in speakers and character.name != 'Narrator']
    default_name = (preferences.get('voice') or os.environ.get('VOICE_PROVIDER', 'system')).lower()
    paid_names={'elevenlabs','runpod_voice','openai_realtime'}
    used={name for name in [default_name,*(character.voice_provider for character in selected)] if name in paid_names}
    if not used:
        return {'segments':[], 'estimated_micros':0}, None
    paid = {name:configured_voice_settings(name, preferences.get('local_config')) for name in used}
    local = VoiceSettings(provider='system')
    default = paid.get(default_name,local)
    overrides = {character.name: paid.get(character.voice_provider,local)
                 for character in selected if character.voice_provider}
    voices = {character.name: character.voice_id for character in selected}
    rates = {character.name: character.speaking_rate for character in selected}
    quote = paid_voice_quote(plan, voices, rates, default, overrides)
    if not quote['segments']:
        return quote, None
    binding = {'default_paid':default_name in paid_names,
               'overrides':{name: settings.provider for name, settings in sorted(overrides.items())},
               'voices':dict(sorted(voices.items())), 'rates':dict(sorted(rates.items())),
               'quote':quote}
    if used == {'elevenlabs'}: binding['settings']=paid['elevenlabs'].cache_dump()
    else: binding['settings_by_provider']={name:settings.cache_dump() for name,settings in sorted(paid.items())}
    return quote, binding
