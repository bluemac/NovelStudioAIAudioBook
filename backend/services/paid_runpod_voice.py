"""Durable RunPod speech attempts; never resubmit an uncertain POST."""
from sqlalchemy import select

from ..database.db import Session
from ..models import ProviderAttempt
from ..providers.runpod_voice import RunpodVoiceProvider
from .costing.attempts import begin_attempt,resume_attempt,record_submission,record_response,record_confirmed_charge,mark_uncertain
from .costing.budget import dollars_to_micros

class RunpodVoiceSubmissionUncertain(RuntimeError):
    pass

def generate_paid_runpod_voice(job_id,item_key,request_hash,estimate_micros,approved_token,text,voice,output,emotion,speed,settings,check_cancel,provider=None):
    provider=provider or RunpodVoiceProvider(settings.runpod_voice_map)
    args=dict(provider='runpod_voice',category='voice',item_key=item_key,request_hash=request_hash,
              estimate_micros=estimate_micros,reserve_micros=estimate_micros,approved_estimate_token=approved_token)
    with Session() as db:
        exists=db.scalar(select(ProviderAttempt.id).where(ProviderAttempt.job_id==job_id,
            ProviderAttempt.category=='voice',ProviderAttempt.item_key==item_key)) is not None
    ids=[];remote=[]
    if exists:
        attempt,created=begin_attempt(job_id,**args)
        if created:raise RuntimeError('Voice attempt state changed unexpectedly')
        ids.append(attempt)
        try:remote.append(resume_attempt(attempt))
        except RuntimeError as exc:raise RunpodVoiceSubmissionUncertain('The previous RunPod voice request is uncertain and may have been billed; automatic resubmission is disabled') from exc
    def authorize():
        attempt,created=begin_attempt(job_id,**args)
        if not created:raise RunpodVoiceSubmissionUncertain('The previous RunPod voice request is uncertain and may have been billed; automatic resubmission is disabled')
        ids.append(attempt);return True
    def submitted(value):record_submission(ids[0],value);remote.append(value)
    def response(metadata):
        record_response(ids[0]);cost=metadata.get('cost')
        if cost is not None and remote:
            try:amount=dollars_to_micros(cost)
            except ValueError:return
            record_confirmed_charge(ids[0],amount,evidence_kind='provider_receipt',evidence_reference=remote[0])
    try:
        provider.synthesize(text,voice,output,emotion,speed,check_cancel,authorize=authorize,
            remote_id=remote[0] if remote else None,on_submitted=submitted,on_response=response)
    except Exception as exc:
        if ids:
            try:mark_uncertain(ids[0],cancelled=isinstance(exc,InterruptedError))
            except Exception:pass
        raise
