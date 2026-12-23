"""Idempotency records for locally committed creation transactions."""
import hashlib
import json
from fastapi import HTTPException
from sqlalchemy import text
from ..models import Chapter, CreationReceipt, Novel, ReferenceGenerationJob, RecurringSeries, Job


def fingerprint(scope: str, payload: object) -> str:
    encoded=json.dumps({'scope':scope,'payload':payload},sort_keys=True,ensure_ascii=True,separators=(',',':')).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def begin_creation(db, token, scope: str, payload: object):
    """Acquire the write lock before inspecting a key; None retains legacy behavior."""
    if token is None:return None
    db.execute(text('BEGIN IMMEDIATE'))
    key=str(token)
    digest=fingerprint(scope,payload)
    receipt=db.get(CreationReceipt,key)
    if receipt:
        if receipt.fingerprint=='':
            raise HTTPException(409,'This creation operation was cancelled; start a new operation')
        if receipt.scope!=scope or receipt.fingerprint!=digest:
            raise HTTPException(409,'This operation key was already used for different creation data')
        return receipt
    return None


def save_receipt(db, token, scope: str, payload: object, ids: list[int]):
    if token is not None:
        db.add(CreationReceipt(token=str(token),scope=scope,fingerprint=fingerprint(scope,payload),resource_ids=json.dumps(ids)))


def receipt_resources(db, receipt):
    ids=json.loads(receipt.resource_ids)
    if receipt.scope=='novel':
        records=[db.get(Novel,item) for item in ids]
    elif receipt.scope.startswith('recurring:'):
        try: template_id=int(receipt.scope.rsplit(':',1)[1])
        except (IndexError,ValueError): raise HTTPException(410,'Creation receipt is unavailable',headers={'Cache-Control':'no-store'})
        records=[db.get(RecurringSeries,item) for item in ids]
        if len(ids)!=1 or any(record is not None and record.template_job_id!=template_id for record in records):
            raise HTTPException(410,'Creation receipt is unavailable',headers={'Cache-Control':'no-store'})
    elif receipt.scope.startswith('episode-job:'):
        try: chapter_id=int(receipt.scope.rsplit(':',1)[1])
        except (IndexError,ValueError): raise HTTPException(410,'Creation receipt is unavailable',headers={'Cache-Control':'no-store'})
        records=[db.get(Job,item) for item in ids]
        if len(ids)!=1 or any(record is not None and record.chapter_id!=chapter_id for record in records):
            raise HTTPException(410,'Creation receipt is unavailable',headers={'Cache-Control':'no-store'})
    elif receipt.scope.startswith('episode-retry:'):
        try: job_id=int(receipt.scope.rsplit(':',1)[1])
        except (IndexError,ValueError): raise HTTPException(410,'Retry receipt is unavailable',headers={'Cache-Control':'no-store'})
        records=[db.get(Job,item) for item in ids]
        if len(ids)!=1 or ids[0]!=job_id or any(record is None or record.retry_marker!=receipt.token for record in records):
            raise HTTPException(410,'Retried job is no longer verifiable',headers={'Cache-Control':'no-store'})
        return records
    elif receipt.scope.startswith('reference-retry:'):
        try: job_id=int(receipt.scope.rsplit(':',1)[1])
        except (IndexError,ValueError): raise HTTPException(410,'Creation receipt is unavailable',headers={'Cache-Control':'no-store'})
        records=[db.get(ReferenceGenerationJob,item) for item in ids]
        if len(ids)!=1 or ids[0]!=job_id or any(record is None or record.retry_marker!=receipt.token for record in records):
            raise HTTPException(410,'Retried job is no longer verifiable',headers={'Cache-Control':'no-store'})
        return records
    elif receipt.scope.startswith('reference-job:'):
        try: character_id=int(receipt.scope.rsplit(':',1)[1])
        except (IndexError,ValueError): raise HTTPException(410,'Creation receipt is unavailable',headers={'Cache-Control':'no-store'})
        records=[db.get(ReferenceGenerationJob,item) for item in ids]
        if any(record is not None and record.character_id!=character_id for record in records):
            raise HTTPException(410,'Creation receipt is unavailable',headers={'Cache-Control':'no-store'})
    else:
        try: novel_id=int(receipt.scope.rsplit(':',1)[1])
        except (IndexError,ValueError): raise HTTPException(410,'Creation receipt is unavailable',headers={'Cache-Control':'no-store'})
        records=[db.get(Chapter,item) for item in ids]
        if any(record is not None and record.novel_id!=novel_id for record in records):
            raise HTTPException(410,'Creation receipt is unavailable',headers={'Cache-Control':'no-store'})
    if not records or any(record is None or record.creation_marker!=receipt.token for record in records):
        raise HTTPException(410,'Created records are no longer available',headers={'Cache-Control':'no-store'})
    return records
