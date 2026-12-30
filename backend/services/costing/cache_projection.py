"""Advisory cache-aware estimate; authorization still uses the conservative quote."""
import hashlib
import json
import re
from pathlib import Path
from sqlalchemy import select
from fastapi import HTTPException
from ..reference_conditioning import reference_identity
from ...models import Character
from ...providers.voice import configured_voice_settings


def verified_cache(path: Path) -> bool:
    """Read existing integrity metadata only; never create or repair cache files."""
    sidecar=path.with_name(path.name+'.sha256')
    try:
        if path.is_symlink() or sidecar.is_symlink() or not path.is_file() or not sidecar.is_file(): return False
        expected=sidecar.read_text(encoding='ascii')
        if not re.fullmatch(r'[0-9a-f]{64}\n',expected): return False
        digest=hashlib.sha256();size=0
        with path.open('rb') as source:
            while chunk:=source.read(1024*1024):
                size+=len(chunk)
                if size>100*1024*1024:return False
                digest.update(chunk)
        return size>0 and digest.hexdigest()==expected.strip()
    except (OSError,UnicodeError): return False


def cache_projection(db, chapter, plan, image_settings, preferences, voice_quote, regenerated_images, regenerated_speech, cache_dir):
    """Count only exact, verified cache hits without writing reference snapshots."""
    paid_voice={entry['segment_id']:entry['estimate_micros'] for entry in voice_quote['segments']}
    chars={c.name:c for c in db.scalars(select(Character).where(Character.novel_id==chapter.novel_id))}
    default_name=preferences.get('voice') or None;local=preferences.get('local_config')
    voice_hits=[]
    for scene in plan.scenes:
        for segment in scene.segments:
            sid=str(segment.id)
            if sid not in paid_voice or segment.id in regenerated_speech:continue
            char=chars.get(segment.speaker)
            try:
                provider=(char.voice_provider if char and char.name!='Narrator' and char.voice_provider else default_name)
                settings=configured_voice_settings(provider,local)
            except ValueError:continue
            voice=char.voice_id if char else 'en-us';rate=char.speaking_rate if char else 1.0
            parts=['speech-v2',voice,segment.emotion,segment.text]
            if rate!=1.0:parts.extend(['speed',rate])
            if settings.provider!='system':parts.extend(['provider',settings.cache_dump()])
            key=hashlib.sha256(json.dumps(parts,ensure_ascii=False).encode()).hexdigest()
            if verified_cache(cache_dir/(key+'.wav')):voice_hits.append(paid_voice[sid])
    image_keys=set();reference_keys=set();unknown_references=0;reference_identities={}
    for index,scene in enumerate(plan.scenes):
        if index in regenerated_images or scene.image_asset_id is not None:continue
        reference_key=None
        if scene.reference_item_id is not None:
            if scene.reference_item_id not in reference_identities:
                try:
                    item, _, _, _, digest = reference_identity(db, chapter, scene, image_settings)
                    reference_identities[scene.reference_item_id] = f'{item.id}:{digest}'
                except (HTTPException, OSError, ValueError):
                    reference_identities[scene.reference_item_id] = None
            reference_key = reference_identities[scene.reference_item_id]
            if reference_key is None:
                unknown_references+=1
                continue
        key=image_settings.cache_key(scene.visual_prompt,reference_key)
        if verified_cache(cache_dir/(key+'.png')):
            image_keys.add(key)
            if reference_key is not None: reference_keys.add(key)
    image_savings=len(image_keys)*image_settings.price_micros
    return {'verified_cached_speech_segments':len(voice_hits),'verified_cached_images':len(image_keys),
            'verified_cached_reference_images':len(reference_keys),'unavailable_references':unknown_references,
            'speech_savings_micros':sum(voice_hits),'image_savings_micros':image_savings,
            'note':'Advisory snapshot of verified cache files. Invalid or unavailable references and other reuse are not counted. Files can change, so authorization remains conservative.'}
