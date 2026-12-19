"""Validate and content-address local user-supplied illustration assets."""
import hashlib
import io
import tempfile
from pathlib import Path

from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from ..database.db import ROOT

MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 16_777_216
FORMATS = {'.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG', '.webp': 'WEBP'}

async def store_image(novel_id: int, file: UploadFile) -> str:
    suffix = Path(file.filename or '').suffix.lower()
    if suffix not in FORMATS: raise HTTPException(400, 'Illustration must be PNG, JPEG, or WebP')
    chunks, total = [], 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk: break
        total += len(chunk)
        if total > MAX_BYTES: raise HTTPException(413, 'Illustration exceeds 20 MB')
        chunks.append(chunk)
    if not total: raise HTTPException(400, 'Illustration file is empty')
    try:
        with Image.open(io.BytesIO(b''.join(chunks))) as source:
            if source.format != FORMATS[suffix] or source.width * source.height > MAX_PIXELS:
                raise ValueError('Unexpected format or image dimensions')
            source.load()
            image = ImageOps.exif_transpose(source).convert('RGB')
            out = io.BytesIO(); image.save(out, format='PNG')
            normalized = out.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise HTTPException(400, 'Illustration is invalid or exceeds the image dimension limit') from exc
    folder = ROOT / 'novels' / str(novel_id) / 'illustrations'
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / (hashlib.sha256(normalized).hexdigest() + '.png')
    with tempfile.NamedTemporaryFile(dir=folder, suffix='.png', delete=False) as tmp:
        path = Path(tmp.name)
        tmp.write(normalized)
    try: path.replace(final)
    finally: path.unlink(missing_ok=True)
    return str(final.relative_to(ROOT))
