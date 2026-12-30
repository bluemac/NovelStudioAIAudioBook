"""Conservative, durable reservations for billable requests.

Reservations are never automatically released: a failed or timed-out request may
still have been billed. Amounts are configured estimates, not provider invoices.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from sqlalchemy import and_, case, func, or_, select, text
from ...database.db import Session
from ...models import Job, UsageReservation, RemoteImageRequest, ProviderAttempt, PaidVoicePreviewAttempt, PaidDirectorAttempt, PaidSoundAttempt, PaidReferenceAttempt, PaidSceneCandidateAttempt, PaidAnimationCandidateAttempt, VoiceCloneAttempt

MICROS = Decimal('1000000')
MAX_MICROS = 1_000_000_000_000

def paid_generation_enabled() -> bool:
    # Explicit backend-only opt-in; estimates cannot guarantee provider invoices.
    import os
    return os.environ.get('NOVELSTUDIO_ENABLE_PAID_GENERATION', '').strip().lower() == 'true'

def dollars_to_micros(value) -> int:
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount > Decimal('1000000') or amount * MICROS != (amount * MICROS).to_integral_value():
            raise ValueError
        return int(amount * MICROS)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError('Amount must be between $0 and $1,000,000 with at most six decimal places') from exc

def configured_monthly_limit() -> int:
    import os
    value = os.environ.get('MONTHLY_BUDGET_USD', '')
    if not value: raise ValueError('Set MONTHLY_BUDGET_USD before using a paid provider')
    amount = dollars_to_micros(value)
    if amount <= 0: raise ValueError('MONTHLY_BUDGET_USD must be greater than zero')
    return amount

def month_start() -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0, tzinfo=None)

def monthly_reserved(db) -> int:
    # Unknown previous-month submissions may still result in a current bill.
    # Carry them until there is confirmed evidence; legacy reservations with no
    # attempt record are unknown too. A confirmed older charge also counts in
    # the month in which it was recorded, since invoice attribution is unknown.
    cutoff = month_start()
    settled_before_cutoff = (select(ProviderAttempt.id).where(
        ProviderAttempt.legacy_reservation_id == UsageReservation.id,
        or_(and_(ProviderAttempt.confirmed_micros.is_not(None), ProviderAttempt.updated_at < cutoff),
            and_(ProviderAttempt.confirmed_micros.is_(None), ProviderAttempt.reviewed_at.is_not(None), ProviderAttempt.created_at < cutoff))).exists())
    legacy = int(db.scalar(select(func.coalesce(func.sum(UsageReservation.amount_micros), 0)).where(
        or_(UsageReservation.created_at >= cutoff, and_(~settled_before_cutoff, UsageReservation.reviewed_at.is_(None))))) or 0)
    exposure = case((ProviderAttempt.confirmed_micros > ProviderAttempt.reserved_micros, ProviderAttempt.confirmed_micros), else_=ProviderAttempt.reserved_micros)
    incremental = case((ProviderAttempt.legacy_reservation_id.is_not(None), exposure - ProviderAttempt.reserved_micros), else_=exposure)
    extra = int(db.scalar(select(func.coalesce(func.sum(incremental), 0)).where(or_(
        ProviderAttempt.created_at >= cutoff,
        and_(ProviderAttempt.confirmed_micros.is_(None), ProviderAttempt.reviewed_at.is_(None)),
        and_(ProviderAttempt.confirmed_micros.is_not(None), ProviderAttempt.updated_at >= cutoff)))) or 0)
    # A user's review is not a receipt. It only removes reviewed prior-month
    # estimates from this month's application reservation total.
    preview_exposure=case((PaidVoicePreviewAttempt.confirmed_micros>PaidVoicePreviewAttempt.estimate_micros,
                           PaidVoicePreviewAttempt.confirmed_micros),else_=PaidVoicePreviewAttempt.estimate_micros)
    previews = int(db.scalar(select(func.coalesce(func.sum(preview_exposure), 0)).where(or_(
        PaidVoicePreviewAttempt.created_at>=cutoff,
        and_(PaidVoicePreviewAttempt.confirmed_micros.is_(None),PaidVoicePreviewAttempt.reviewed_at.is_(None)),
        and_(PaidVoicePreviewAttempt.confirmed_micros.is_not(None),PaidVoicePreviewAttempt.confirmed_at>=cutoff)))) or 0)
    directors = int(db.scalar(select(func.coalesce(func.sum(PaidDirectorAttempt.estimate_micros), 0)).where(
        or_(PaidDirectorAttempt.created_at>=cutoff,PaidDirectorAttempt.reviewed_at.is_(None)))) or 0)
    sounds = int(db.scalar(select(func.coalesce(func.sum(PaidSoundAttempt.estimate_micros), 0)).where(
        or_(PaidSoundAttempt.created_at>=cutoff,PaidSoundAttempt.reviewed_at.is_(None)))) or 0)
    references = int(db.scalar(select(func.coalesce(func.sum(PaidReferenceAttempt.estimate_micros), 0)).where(
        or_(PaidReferenceAttempt.created_at>=cutoff,PaidReferenceAttempt.reviewed_at.is_(None)))) or 0)
    clones = int(db.scalar(select(func.coalesce(func.sum(VoiceCloneAttempt.estimate_micros), 0)).where(
        or_(VoiceCloneAttempt.created_at>=cutoff,VoiceCloneAttempt.reviewed_at.is_(None)))) or 0)
    candidates = int(db.scalar(select(func.coalesce(func.sum(PaidSceneCandidateAttempt.estimate_micros), 0)).where(
        or_(PaidSceneCandidateAttempt.created_at>=cutoff,PaidSceneCandidateAttempt.reviewed_at.is_(None)))) or 0)
    animation_exposure=case((PaidAnimationCandidateAttempt.confirmed_micros>PaidAnimationCandidateAttempt.estimate_micros,
                             PaidAnimationCandidateAttempt.confirmed_micros),else_=PaidAnimationCandidateAttempt.estimate_micros)
    animations=int(db.scalar(select(func.coalesce(func.sum(animation_exposure),0)).where(or_(
        PaidAnimationCandidateAttempt.created_at>=cutoff,
        and_(PaidAnimationCandidateAttempt.confirmed_micros.is_(None),PaidAnimationCandidateAttempt.reviewed_at.is_(None)),
        and_(PaidAnimationCandidateAttempt.confirmed_micros.is_not(None),PaidAnimationCandidateAttempt.updated_at>=cutoff)))) or 0)
    return legacy + extra + previews + directors + sounds + references + clones + candidates + animations

def _reserve_image(db, job, price_micros: int, provider: str):
    if isinstance(price_micros, bool) or not isinstance(price_micros, int) or not 0 <= price_micros <= MAX_MICROS:
        raise ValueError('Image reservation must be a non-negative integer amount in micros')
    if not job or job.status != 'running': raise RuntimeError('Job is not running')
    if job.cancel_requested: raise InterruptedError('Cancelled by user')
    if job.images_attempted >= job.max_images:
        raise RuntimeError('Image attempt limit reached; approve a higher limit before retrying')
    reservation = None
    if price_micros:
        monthly_limit = min(configured_monthly_limit(), job.monthly_limit_micros)
        if job.reserved_micros + price_micros > job.max_cost_micros:
            raise RuntimeError('Episode spending reservation limit reached')
        if monthly_reserved(db) + price_micros > monthly_limit:
            raise RuntimeError('Monthly spending reservation limit reached')
        reservation = UsageReservation(job_id=job.id, provider=provider, category='image', amount_micros=price_micros)
        db.add(reservation)
        job.reserved_micros += price_micros
    job.images_attempted += 1
    return reservation


def reserve_image_attempt(job_id: int, price_micros: int, provider: str = 'openai') -> int | None:
    """Atomically enforce image count and configured estimated spending limits."""
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        reservation = _reserve_image(db, db.get(Job, job_id), price_micros, provider)
        db.flush()
        result = reservation.id if reservation else None
        db.commit()
        return result


def reserve_openai_image_attempt(job_id: int, cache_key: str, price_micros: int) -> int:
    """Record non-resumable intent once; an uncertain POST is never repeated."""
    import re
    if not re.fullmatch(r'[0-9a-f]{64}', cache_key) or price_micros <= 0: raise ValueError('Invalid image attempt settings')
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        existing=db.scalar(select(ProviderAttempt).where(ProviderAttempt.job_id==job_id,ProviderAttempt.category=='image',ProviderAttempt.item_key==cache_key))
        if existing: raise RuntimeError('Image submission outcome may be billable; automatic resubmission is disabled. Reconcile the attempt before starting a new job.')
        reservation=_reserve_image(db,db.get(Job,job_id),price_micros,'openai');db.flush()
        db.add(ProviderAttempt(job_id=job_id,legacy_reservation_id=reservation.id,provider='openai',category='image',
            item_key=cache_key,request_hash=cache_key,estimate_micros=price_micros,reserved_micros=price_micros,status='intent'))
        result=reservation.id;db.commit();return result


def reserve_or_resume_runpod(job_id: int, cache_key: str, price_micros: int) -> tuple[int, int, str | None]:
    """Persist intent before POST; never retry an intent with an unknown outcome."""
    import re
    if (not isinstance(cache_key, str) or not re.fullmatch(r'[0-9a-f]{64}', cache_key) or
        isinstance(price_micros, bool) or not isinstance(price_micros, int) or not 0 < price_micros <= MAX_MICROS):
        raise ValueError('A valid request hash and positive Runpod reservation are required')
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        job = db.get(Job, job_id)
        if not job or job.status != 'running': raise RuntimeError('Job is not running')
        if job.cancel_requested: raise InterruptedError('Cancelled by user')
        intent = db.scalar(select(RemoteImageRequest).where(RemoteImageRequest.job_id == job_id, RemoteImageRequest.cache_key == cache_key))
        if intent:
            reservation = db.get(UsageReservation, intent.reservation_id)
            if not reservation or reservation.amount_micros != price_micros:
                raise RuntimeError('Runpod request pricing differs from its existing reservation')
            if not intent.remote_id:
                raise RuntimeError('Runpod submission outcome is uncertain; automatic resubmission is disabled. Reconcile the request with the provider before creating a new job.')
            return intent.id, intent.reservation_id, intent.remote_id
        reservation = _reserve_image(db, job, price_micros, 'runpod')
        db.flush()
        intent = RemoteImageRequest(job_id=job_id, cache_key=cache_key, reservation_id=reservation.id)
        db.add(intent)
        db.flush()
        db.add(ProviderAttempt(job_id=job_id, legacy_reservation_id=reservation.id, provider='runpod', category='image',
                               item_key=cache_key, request_hash=cache_key, estimate_micros=price_micros,
                               reserved_micros=price_micros, status='intent'))
        result = (intent.id, reservation.id, None)
        db.commit()
        return result


def record_runpod_submission(intent_id: int, remote_id: str) -> None:
    import re
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', remote_id): raise ValueError('Invalid Runpod job ID')
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        intent = db.get(RemoteImageRequest, intent_id)
        if not intent: raise RuntimeError('Runpod submission intent is no longer available')
        if intent.remote_id is not None:
            if intent.remote_id == remote_id: return
            raise RuntimeError('Runpod submission intent is no longer available')
        intent.remote_id = remote_id
        attempt = db.scalar(select(ProviderAttempt).where(ProviderAttempt.legacy_reservation_id == intent.reservation_id))
        if attempt:
            attempt.remote_id = remote_id
            attempt.reviewed_at = None
            if attempt.confirmed_micros is None and attempt.status not in ('cancelled_uncertain', 'response_received'): attempt.status = 'submitted'
        db.commit()

def record_provider_usage(reservation_id: int | None, usage: dict | None) -> None:
    if reservation_id is None: return
    import json
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        reservation = db.get(UsageReservation, reservation_id)
        if reservation:
            # Token usage is reported by the provider; the dollar amount remains an estimate.
            reservation.status = 'response_received'
            reservation.reviewed_at = None
            filtered = {k: v for k, v in (usage or {}).items() if k in ('input_tokens', 'output_tokens', 'total_tokens') and isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 1000000000}
            reservation.usage_json = json.dumps(filtered, separators=(',', ':')) if filtered else None
            attempt = db.scalar(select(ProviderAttempt).where(ProviderAttempt.legacy_reservation_id == reservation_id))
            if attempt and attempt.confirmed_micros is None: attempt.status = 'response_received'; attempt.reviewed_at = None
            db.commit()
