"""Durable paid video attempt handling, separate from episode activation."""
from sqlalchemy import select

from ..database.db import Session
from ..models import ProviderAttempt
from ..providers.video.runpod_hailuo import RunpodHailuoProvider
from .costing.attempts import begin_attempt, resume_attempt, record_submission, record_response, record_confirmed_charge, mark_uncertain
from .costing.budget import dollars_to_micros


def generate_paid_video(job_id, scene_key, request_hash, estimate_micros, approved_token, image, prompt,
                        clip_seconds, output, check_cancel, provider=None, provider_name='runpod_hailuo'):
    """Reserve before submit, or poll a previously recorded remote ID only."""
    provider=provider or RunpodHailuoProvider()
    args=dict(provider=provider_name,category='video',item_key=scene_key,request_hash=request_hash,
              estimate_micros=estimate_micros,reserve_micros=estimate_micros,approved_estimate_token=approved_token)
    with Session() as db:
        existing=db.scalar(select(ProviderAttempt).where(ProviderAttempt.job_id==job_id,
            ProviderAttempt.category=='video',ProviderAttempt.item_key==scene_key))
        exists=existing is not None
    ids=[];remote=[]
    if exists:
        attempt,created=begin_attempt(job_id,**args)
        if created:raise RuntimeError('Video attempt state changed unexpectedly')
        ids.append(attempt);remote.append(resume_attempt(attempt))
    def authorize():
        attempt,created=begin_attempt(job_id,**args)
        if not created:raise RuntimeError('Video submission outcome is uncertain; automatic resubmission is disabled')
        ids.append(attempt);return True
    def submitted(value):
        record_submission(ids[0],value);remote.append(value)
    def response(metadata):
        record_response(ids[0])
        value=metadata.get('cost')
        if value is not None and remote:
            try: amount=dollars_to_micros(value)
            except ValueError: return  # More precision than our ledger supports; keep charge unknown.
            record_confirmed_charge(ids[0],amount,evidence_kind='provider_receipt',evidence_reference=remote[0])
    try:
        provider.generate(image,prompt,clip_seconds,output,check_cancel,authorize=authorize,
            remote_id=remote[0] if remote else None,on_submitted=submitted,on_response=response)
    except Exception as exc:
        if ids:
            try: mark_uncertain(ids[0],cancelled=isinstance(exc,InterruptedError))
            except Exception: pass  # Existing durable intent remains reserved.
        raise
