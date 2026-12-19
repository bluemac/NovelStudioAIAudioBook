"""Conservative, durable reservations for billable requests.

Reservations are never automatically released: a failed or timed-out request may
still have been billed. Amounts are configured estimates, not provider invoices.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from sqlalchemy import func, select, text
from ...database.db import Session
from ...models import Job, UsageReservation, RemoteImageRequest

MICROS = Decimal('1000000')

def paid_generation_enabled() -> bool:
    # Provider spending-limit enforcement is delayed and dollar charges cannot
    # be guaranteed from token estimates. Fail closed under the strict budget requirement.
    return False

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
    return int(db.scalar(select(func.coalesce(func.sum(UsageReservation.amount_micros), 0)).where(UsageReservation.created_at >= month_start())) or 0)

def _reserve_image(db, job, price_micros: int, provider: str):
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


def reserve_or_resume_runpod(job_id: int, cache_key: str, price_micros: int) -> tuple[int, int, str | None]:
    """Persist intent before POST; never retry an intent with an unknown outcome."""
    if price_micros <= 0: raise ValueError('A positive Runpod reservation is required')
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        job = db.get(Job, job_id)
        if not job or job.status != 'running': raise RuntimeError('Job is not running')
        if job.cancel_requested: raise InterruptedError('Cancelled by user')
        intent = db.scalar(select(RemoteImageRequest).where(RemoteImageRequest.job_id == job_id, RemoteImageRequest.cache_key == cache_key))
        if intent:
            if not intent.remote_id:
                raise RuntimeError('Runpod submission outcome is uncertain; automatic resubmission is disabled. Reconcile the request with the provider before creating a new job.')
            return intent.id, intent.reservation_id, intent.remote_id
        reservation = _reserve_image(db, job, price_micros, 'runpod')
        db.flush()
        intent = RemoteImageRequest(job_id=job_id, cache_key=cache_key, reservation_id=reservation.id)
        db.add(intent)
        db.flush()
        result = (intent.id, reservation.id, None)
        db.commit()
        return result


def record_runpod_submission(intent_id: int, remote_id: str) -> None:
    import re
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', remote_id): raise ValueError('Invalid Runpod job ID')
    with Session() as db:
        db.execute(text('BEGIN IMMEDIATE'))
        intent = db.get(RemoteImageRequest, intent_id)
        if not intent or intent.remote_id is not None: raise RuntimeError('Runpod submission intent is no longer available')
        intent.remote_id = remote_id
        db.commit()

def record_provider_usage(reservation_id: int | None, usage: dict | None) -> None:
    if reservation_id is None: return
    import json
    with Session() as db:
        reservation = db.get(UsageReservation, reservation_id)
        if reservation:
            # Token usage is reported by the provider; the dollar amount remains an estimate.
            reservation.status = 'response_received'
            filtered = {k: v for k, v in (usage or {}).items() if k in ('input_tokens', 'output_tokens', 'total_tokens') and isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 1000000000}
            reservation.usage_json = json.dumps(filtered, separators=(',', ':')) if filtered else None
            db.commit()
