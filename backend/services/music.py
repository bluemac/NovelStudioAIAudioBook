"""Validate and store user-authorized local background audio."""
import hashlib
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path
from fastapi import HTTPException, UploadFile
from ..database.db import ROOT

MAX_AUDIO_BYTES = 50 * 1024 * 1024
FORMATS = {'.mp3': 'mp3', '.wav': 'wav', '.m4a': 'mov'}

async def store_music(novel_id: int, file: UploadFile, *, kind: str = 'music') -> str:
    if kind not in ('music', 'sounds'): raise ValueError('Unknown audio category')
    label = 'Music' if kind == 'music' else 'Sound effect'
    suffix = Path(file.filename or '').suffix.lower()
    if suffix not in FORMATS: raise HTTPException(400, f'{label} must be MP3, WAV, or M4A')
    folder = ROOT / 'novels' / str(novel_id) / kind
    folder.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        digest = hashlib.sha256(); size = 0
        with tempfile.NamedTemporaryFile(dir=folder, suffix=suffix, delete=False) as tmp:
            temp_path = Path(tmp.name)
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk: break
                size += len(chunk)
                if size > MAX_AUDIO_BYTES: raise HTTPException(413, f'{label} exceeds 50 MB')
                digest.update(chunk); tmp.write(chunk)
        if size == 0: raise HTTPException(400, f'{label} file is empty')
        command = [os.environ.get('FFPROBE', 'ffprobe'), '-v', 'error', '-protocol_whitelist', 'file,pipe',
                   '-f', FORMATS[suffix], '-show_entries', 'stream=codec_type:format=duration', '-of', 'json', str(temp_path)]
        try:
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
            metadata = json.loads(result.stdout)
            duration = float(metadata.get('format', {}).get('duration', 0))
            if not math.isfinite(duration) or duration <= 0 or not any(s.get('codec_type') == 'audio' for s in metadata.get('streams', [])):
                raise ValueError('No playable audio stream')
        except FileNotFoundError as exc:
            raise HTTPException(503, 'FFprobe is required to validate audio uploads') from exc
        except (subprocess.SubprocessError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise HTTPException(400, f'{label} file does not contain valid playable audio') from exc
        final = folder / (digest.hexdigest() + suffix)
        temp_path.replace(final); temp_path = None
        return str(final.relative_to(ROOT))
    finally:
        if temp_path is not None: temp_path.unlink(missing_ok=True)
