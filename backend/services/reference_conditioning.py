"""Immutable snapshots of approved references for a queued chapter."""
import hashlib
import io
import tempfile
from pathlib import Path
from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from ..database.db import ROOT
from ..models import Character, CharacterReferenceItem, ImageAsset
from ..providers.runpod_limits import MAX_REFERENCE_BYTES


def reference_identity(db, chapter, scene, settings, regenerated=False):
    """Validate a scene reference and hash its source without writing a snapshot."""
    if settings.provider not in ('comfyui', 'runpod'):
        raise HTTPException(400, 'The configured image provider does not support character reference conditioning')
    if scene.image_asset_id is not None and not regenerated:
        raise HTTPException(400, 'Choose generated artwork or an uploaded illustration for a conditioned scene')
    row = db.execute(select(CharacterReferenceItem, Character, ImageAsset)
        .join(Character, Character.id == CharacterReferenceItem.character_id)
        .join(ImageAsset, ImageAsset.id == CharacterReferenceItem.image_asset_id)
        .where(CharacterReferenceItem.id == scene.reference_item_id)).first()
    if not row: raise HTTPException(400, 'Character reference is unavailable')
    item, character, image = row
    if (character.novel_id != chapter.novel_id or image.novel_id != chapter.novel_id or not (item.approved or item.autopilot_authorized)
        or item.start_chapter is None or item.start_chapter > chapter.number
        or (item.end_chapter is not None and item.end_chapter < chapter.number)):
        raise HTTPException(400, 'Character reference is not authorized and available for this chapter')
    source = (ROOT / image.path).resolve()
    if not source.is_relative_to(ROOT) or not source.is_file(): raise HTTPException(400, 'Character reference image is unavailable')
    if source.stat().st_size > 25 * 1024 * 1024: raise HTTPException(400, 'Character reference image is too large')
    if settings.provider == 'runpod' and source.stat().st_size > MAX_REFERENCE_BYTES:
        raise HTTPException(400, 'RunPod character references must be at most 6 MiB')
    data = source.read_bytes()
    if not data or len(data) > 25 * 1024 * 1024: raise HTTPException(400, 'Character reference image is invalid or too large')
    if settings.provider == 'runpod' and len(data) > MAX_REFERENCE_BYTES:
        raise HTTPException(400, 'RunPod character references must be at most 6 MiB')
    try:
        with Image.open(io.BytesIO(data)) as reference:
            if reference.format != 'PNG' or reference.width * reference.height > 16_777_216: raise ValueError('Invalid image format or size')
            reference.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise HTTPException(400, 'Character reference image is invalid or too large') from exc
    return item, character, image, data, hashlib.sha256(data).hexdigest()


def snapshot_references(db, chapter, plan, settings, regenerated):
    snapshot = {}
    for index, scene in enumerate(plan.scenes):
        if scene.reference_item_id is None: continue
        item, character, image, data, digest = reference_identity(db, chapter, scene, settings, index in regenerated)
        folder = ROOT / 'reference-snapshots'; folder.mkdir(parents=True, exist_ok=True)
        target = folder / (digest + '.png')
        # A content-addressed filename alone does not prove that its contents
        # are intact. Repair damaged files before admitting another job;
        # replacing atomically also preserves readers of an existing snapshot.
        intact = (target.is_file() and not target.is_symlink()
                  and target.stat().st_size == len(data)
                  and hashlib.sha256(target.read_bytes()).hexdigest() == digest)
        if not intact:
            with tempfile.NamedTemporaryFile(dir=folder, suffix='.tmp', delete=False) as tmp:
                path = Path(tmp.name); tmp.write(data)
            try:
                path.replace(target)
            except OSError as exc:
                raise HTTPException(400, 'Character reference snapshot could not be saved') from exc
            finally: path.unlink(missing_ok=True)
        snapshot[str(scene.timeline_id)] = {'reference_id':item.id, 'character_id':character.id,
            'image_id':image.id, 'sha256':digest, 'path':str(target.relative_to(ROOT)),
            'provider':settings.provider, 'workflow':'comfyui-img2img-v1', 'model':settings.checkpoint,
            'model_revision':settings.model_revision, 'prompt':scene.visual_prompt, 'denoise':0.55}
    return snapshot
