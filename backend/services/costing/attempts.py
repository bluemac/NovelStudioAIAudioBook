"""Durable, fail-closed provider attempt accounting; no network dispatch here."""
import re
from sqlalchemy import select, text
from ...database.db import Session
from ...models import Job, ProviderAttempt
from .budget import configured_monthly_limit, monthly_reserved

CATEGORIES = {'llm','voice','image','video','sound'}
SAFE_ID = re.compile(r'[A-Za-z0-9:_-]{1,128}')
HASH = re.compile(r'[0-9a-f]{64}')
MAX_MICROS = 1_000_000_000_000


def _identifier(value: str, label: str, limit: int = 128):
    if not isinstance(value,str) or len(value)>limit or not SAFE_ID.fullmatch(value): raise ValueError(f'Invalid {label}')
    return value


def begin_attempt(job_id: int, *, provider: str, category: str, item_key: str, request_hash: str,
                  estimate_micros: int, reserve_micros: int, approved_estimate_token: str) -> tuple[int,bool]:
    """Reserve once before submission. Existing intent is never permission to POST again.

    The returned bool is true only to the creator. An interrupted submit without
    a remote ID must be reconciled; a known ID may only be polled. This function
    does not activate or call a paid provider.
    """
    _identifier(provider,'provider',40); _identifier(item_key,'item key')
    if category not in CATEGORIES: raise ValueError('Unsupported provider category')
    if not isinstance(request_hash,str) or not HASH.fullmatch(request_hash): raise ValueError('Invalid request hash')
    if not isinstance(approved_estimate_token,str) or not HASH.fullmatch(approved_estimate_token): raise ValueError('Invalid approval token')
    if any(isinstance(v,bool) or not isinstance(v,int) for v in (estimate_micros,reserve_micros)) or not 0 <= estimate_micros <= reserve_micros <= MAX_MICROS or reserve_micros == 0:
        raise ValueError('Reservation must cover a non-negative estimate and be positive')
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        job=db.get(Job,job_id)
        if not job or job.status!='running': raise RuntimeError('Job is not running')
        if job.cancel_requested: raise InterruptedError('Cancelled by user')
        if job.approved_estimate_token != approved_estimate_token: raise RuntimeError('The estimate approval is missing or stale')
        existing=db.scalar(select(ProviderAttempt).where(ProviderAttempt.job_id==job_id,ProviderAttempt.category==category,ProviderAttempt.item_key==item_key))
        if existing:
            if (existing.provider,existing.request_hash,existing.estimate_micros,existing.reserved_micros)!=(provider,request_hash,estimate_micros,reserve_micros):
                raise RuntimeError('An attempt already exists with different provider inputs or pricing')
            return existing.id,False
        if job.max_cost_micros<=0 or job.monthly_limit_micros<=0: raise RuntimeError('No approved episode or monthly budget')
        monthly_limit=min(configured_monthly_limit(),job.monthly_limit_micros)
        if job.reserved_micros+reserve_micros>job.max_cost_micros: raise RuntimeError('Episode spending reservation limit reached')
        if monthly_reserved(db)+reserve_micros>monthly_limit: raise RuntimeError('Monthly spending reservation limit reached')
        attempt=ProviderAttempt(job_id=job.id,provider=provider,category=category,item_key=item_key,request_hash=request_hash,
                                estimate_micros=estimate_micros,reserved_micros=reserve_micros,status='intent')
        db.add(attempt); job.reserved_micros+=reserve_micros; db.flush(); attempt_id=attempt.id; db.commit()
        return attempt_id,True


def resume_attempt(attempt_id: int) -> str:
    with Session() as db:
        attempt=db.get(ProviderAttempt,attempt_id)
        if not attempt: raise RuntimeError('Provider attempt not found')
        if not attempt.remote_id: raise RuntimeError('Submission outcome is uncertain; automatic resubmission is disabled')
        return attempt.remote_id


def record_submission(attempt_id: int, remote_id: str) -> None:
    _identifier(remote_id,'remote ID')
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE')); attempt=db.get(ProviderAttempt,attempt_id)
        if not attempt: raise RuntimeError('Provider attempt not found')
        if attempt.legacy_reservation_id is not None: raise RuntimeError('Use the image adapter to record a legacy submission')
        if attempt.remote_id:
            if attempt.remote_id==remote_id: return
            raise RuntimeError('Attempt already has a different remote ID')
        if attempt.status not in ('intent','uncertain','cancelled_uncertain','response_received','confirmed'): raise RuntimeError('Attempt cannot accept a submission ID')
        attempt.remote_id=remote_id
        attempt.reviewed_at=None
        if attempt.status not in ('cancelled_uncertain','response_received','confirmed'): attempt.status='submitted'
        db.commit()


def mark_uncertain(attempt_id: int, *, cancelled: bool = False) -> None:
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE')); attempt=db.get(ProviderAttempt,attempt_id)
        if not attempt: raise RuntimeError('Provider attempt not found')
        if attempt.confirmed_micros is not None: return
        attempt.reviewed_at=None
        if cancelled or attempt.status=='cancelled_uncertain': attempt.status='cancelled_uncertain'
        else: attempt.status='uncertain'
        db.commit()


def record_response(attempt_id: int) -> None:
    """A response alone is not evidence of an actual dollar amount."""
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE')); attempt=db.get(ProviderAttempt,attempt_id)
        if not attempt: raise RuntimeError('Provider attempt not found')
        if attempt.legacy_reservation_id is not None: raise RuntimeError('Use the image adapter to record a legacy response')
        if attempt.confirmed_micros is None:
            if attempt.status!='cancelled_uncertain': attempt.status='response_received'
            attempt.reviewed_at=None
            db.commit()


def record_confirmed_charge(attempt_id: int, amount_micros: int, *, evidence_kind: str, evidence_reference: str) -> None:
    """For trusted provider adapters only; do not expose as a user-writable API."""
    if isinstance(amount_micros,bool) or not isinstance(amount_micros,int) or not 0<=amount_micros<=MAX_MICROS: raise ValueError('Invalid confirmed charge')
    if evidence_kind not in ('provider_receipt','invoice'): raise ValueError('Unsupported evidence type')
    _identifier(evidence_reference,'evidence reference')
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE')); attempt=db.get(ProviderAttempt,attempt_id)
        if not attempt: raise RuntimeError('Provider attempt not found')
        if attempt.confirmed_micros is not None:
            if (attempt.confirmed_micros,attempt.evidence_kind,attempt.evidence_reference)==(amount_micros,evidence_kind,evidence_reference): return
            raise RuntimeError('Conflicting confirmed charge evidence')
        job=db.get(Job,attempt.job_id)
        if not job: raise RuntimeError('Provider attempt job not found')
        # If a provider exceeds the reservation, record the truth and block
        # further episode/monthly reservations using the larger exposure.
        job.reserved_micros+=max(0,amount_micros-attempt.reserved_micros)
        attempt.confirmed_micros=amount_micros; attempt.evidence_kind=evidence_kind; attempt.evidence_reference=evidence_reference
        attempt.reviewed_at=None
        attempt.status='confirmed'; db.commit()
