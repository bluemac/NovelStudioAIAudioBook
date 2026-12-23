"""Non-binding per-segment voice estimates; no provider calls are made here."""
import os
from sqlalchemy import select
from ...models import Character
from ...providers.elevenlabs_voice import ElevenLabsSettings, resolve_voice_id
from ...providers.voice import VoiceSettings, configured_voice_settings


def paid_voice_quote(plan, voices: dict[str, str], rates: dict[str, float], default: VoiceSettings,
                     overrides: dict[str, VoiceSettings]) -> dict:
    """Estimate every paid segment, including potential cache hits, conservatively."""
    entries = []
    total = 0
    for scene in plan.scenes:
        for segment in scene.segments:
            settings = overrides.get(segment.speaker, default)
            if settings.provider != 'elevenlabs':
                continue
            voice = voices.get(segment.speaker, 'en-us')
            speed = rates.get(segment.speaker, 1.0)
            if not resolve_voice_id(voice, settings.elevenlabs_voice_map):
                raise ValueError('A speaker has no ElevenLabs voice mapping')
            if not 0.7 <= speed <= 1.2:
                raise ValueError('ElevenLabs speech speed must be between 0.7 and 1.2')
            pricing = ElevenLabsSettings(model=settings.elevenlabs_model, voice_map=settings.elevenlabs_voice_map,
                micros_per_1000_characters=settings.elevenlabs_micros_per_1000_characters)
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
    if default_name != 'elevenlabs' and not any(character.voice_provider == 'elevenlabs' for character in selected):
        return {'segments':[], 'estimated_micros':0}, None
    paid = configured_voice_settings('elevenlabs', preferences.get('local_config'))
    local = VoiceSettings(provider='system')
    default = paid if default_name == 'elevenlabs' else local
    overrides = {character.name: paid if character.voice_provider == 'elevenlabs' else local
                 for character in selected if character.voice_provider}
    voices = {character.name: character.voice_id for character in selected}
    rates = {character.name: character.speaking_rate for character in selected}
    quote = paid_voice_quote(plan, voices, rates, default, overrides)
    if not quote['segments']:
        return quote, None
    binding = {'default_paid':default_name == 'elevenlabs',
               'overrides':{name: settings.provider for name, settings in sorted(overrides.items())},
               'voices':dict(sorted(voices.items())), 'rates':dict(sorted(rates.items())),
               'settings':paid.cache_dump(), 'quote':quote}
    return quote, binding
