"""Explicitly approved ElevenLabs instant voice cloning, with durable recovery."""
import asyncio
import hashlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID
from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile
from sqlalchemy import select, text
from ..database.db import Session
from ..models import Character, VoiceCloneAttempt
from ..services.costing.budget import configured_monthly_limit, dollars_to_micros, monthly_reserved, paid_generation_enabled
from ..providers.voice_clone import create_clone

router=APIRouter()
MAX_SAMPLE=15*1024*1024
MAX_TOTAL=30*1024*1024

def character_or_404(db,character_id):
    character=db.get(Character,character_id)
    if not character: raise HTTPException(404,'Character not found')
    return character

def quote(db,character):
    try:
        price=dollars_to_micros(os.environ.get('ELEVENLABS_CLONE_ESTIMATE_USD',''))
        limit=configured_monthly_limit()
        if price<=0: raise ValueError('Set a positive estimate')
    except ValueError as exc:
        raise HTTPException(400,'Configure ELEVENLABS_CLONE_ESTIMATE_USD and MONTHLY_BUDGET_USD on the backend.') from exc
    binding={'character_id':character.id,'revision':character.revision,'estimate_micros':price,'monthly_limit_micros':limit}
    token=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {**binding,'estimate_token':token,'monthly_reserved_micros':monthly_reserved(db)}

def result(row):
    return {'token':row.token,'character_id':row.character_id,'status':row.status,
            'voice_id':row.voice_id,'estimate_micros':row.estimate_micros,
            'reviewed':row.reviewed_at is not None,'created_at':row.created_at.replace(tzinfo=timezone.utc).isoformat()}

@router.get('/api/characters/{character_id}/voice-clone/estimate')
def clone_estimate(character_id:int):
    with Session() as db:return quote(db,character_or_404(db,character_id))

@router.get('/api/characters/{character_id}/voice-clones')
def clone_history(character_id:int):
    with Session() as db:
        character_or_404(db,character_id)
        rows=db.scalars(select(VoiceCloneAttempt).where(VoiceCloneAttempt.character_id==character_id).order_by(VoiceCloneAttempt.created_at.desc()).limit(20))
        return [result(row) for row in rows]

@router.get('/api/voice-clones/{token}')
def clone_status(token:UUID):
    with Session() as db:
        row=db.get(VoiceCloneAttempt,str(token))
        if not row: raise HTTPException(404,'Clone request not found')
        return result(row)

@router.post('/api/voice-clones/{token}/review')
def review_clone(token:UUID,acknowledge:bool=Form(...)):
    if not acknowledge: raise HTTPException(400,'Review the provider account and billing first')
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE')); row=db.get(VoiceCloneAttempt,str(token))
        if not row: raise HTTPException(404,'Clone request not found')
        now=datetime.now(timezone.utc).replace(tzinfo=None)
        if row.status=='intent' and row.created_at>now-timedelta(minutes=30): raise HTTPException(409,'The request may still be running; wait before reviewing it')
        if row.status not in ('intent','uncertain','completed','ready_unassigned','verification_required'): raise HTTPException(409,'This request cannot be reviewed')
        row.reviewed_at=now;db.commit();return result(row)

@router.post('/api/characters/{character_id}/voice-clone')
async def clone_voice(character_id:int, files:list[UploadFile]=File(...), consent:bool=Form(...),paid_confirmed:bool=Form(...),
                      estimate_token:str=Form(...),max_cost_micros:int=Form(...),expected_revision:int=Form(...),
                      idempotency_key:UUID=Header(alias='Idempotency-Key')):
    if not consent: raise HTTPException(400,'Confirm the voice owner authorized cloning and the intended use')
    if not paid_confirmed or not paid_generation_enabled(): raise HTTPException(403,'Paid cloning must be enabled and explicitly confirmed')
    if not os.environ.get('ELEVENLABS_API_KEY'): raise HTTPException(400,'Configure ELEVENLABS_API_KEY on the backend')
    if not 1<=len(files)<=3: raise HTTPException(400,'Provide one to three audio samples')
    samples=[];total=0
    for index,upload in enumerate(files):
        data=await upload.read(MAX_SAMPLE+1);total+=len(data)
        if not data or len(data)>MAX_SAMPLE or total>MAX_TOTAL: raise HTTPException(400,'Samples exceed the upload limit')
        if data.startswith(b'RIFF') and data[8:12]==b'WAVE': ext,mime='wav','audio/wav'
        elif data.startswith(b'ID3') or (len(data)>1 and data[0]==0xff and data[1]&0xe0==0xe0): ext,mime='mp3','audio/mpeg'
        else: raise HTTPException(400,'Samples must be MP3 or WAV audio')
        samples.append((f'sample-{index+1}.{ext}',data,mime))
    fingerprint=hashlib.sha256(json.dumps({'character_id':character_id,'revision':expected_revision,'estimate_token':estimate_token,
        'samples':[hashlib.sha256(item[1]).hexdigest() for item in samples]},sort_keys=True).encode()).hexdigest()
    token=str(idempotency_key)
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        existing=db.get(VoiceCloneAttempt,token)
        if existing:
            if existing.fingerprint!=fingerprint: raise HTTPException(409,'Recovery key belongs to a different request')
            return result(existing)
        character=character_or_404(db,character_id)
        if character.revision!=expected_revision: raise HTTPException(409,'Character changed; reload before cloning')
        active=db.scalar(select(VoiceCloneAttempt.token).where(VoiceCloneAttempt.character_id==character_id,
            VoiceCloneAttempt.status.in_(['intent','uncertain']),VoiceCloneAttempt.reviewed_at.is_(None)).limit(1))
        if active: raise HTTPException(409,'A previous clone may have been submitted; review its status before another request')
        estimate=quote(db,character)
        if estimate_token!=estimate['estimate_token']: raise HTTPException(409,'Estimate changed; review it again')
        if max_cost_micros<estimate['estimate_micros']: raise HTTPException(400,'Approved amount is below the estimate')
        if estimate['monthly_reserved_micros']+estimate['estimate_micros']>estimate['monthly_limit_micros']: raise HTTPException(400,'Monthly reservation limit is too low')
        name=character.name
        row=VoiceCloneAttempt(token=token,character_id=character_id,fingerprint=fingerprint,estimate_micros=estimate['estimate_micros'],status='intent')
        db.add(row);db.commit()
    try:
        voice,verification=await asyncio.to_thread(create_clone,name,samples)
        with Session() as db:
            db.execute(text('BEGIN IMMEDIATE')); row=db.get(VoiceCloneAttempt,token);character=character_or_404(db,character_id)
            row.voice_id=voice
            if verification: row.status='verification_required'
            elif character.revision!=expected_revision or not .7<=character.speaking_rate<=1.2: row.status='ready_unassigned'
            else:
                character.voice_provider='elevenlabs';character.voice_id='elevenlabs:'+voice;character.revision+=1;row.status='completed'
            db.commit();return result(row)
    except Exception as exc:
        logging.warning('Voice clone request failed: %s',type(exc).__name__)
        with Session() as db:
            row=db.get(VoiceCloneAttempt,token)
            if row and row.status=='intent': row.status='uncertain';db.commit()
        raise HTTPException(502,'The clone may have been created or billed. Check its request and your ElevenLabs account before trying again.') from exc
