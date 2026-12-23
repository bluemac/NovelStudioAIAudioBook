"""Non-binding per-segment voice estimates; no provider calls are made here."""
from ...providers.elevenlabs_voice import ElevenLabsSettings
from ...providers.voice import VoiceSettings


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
            if voice not in settings.elevenlabs_voice_map:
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
