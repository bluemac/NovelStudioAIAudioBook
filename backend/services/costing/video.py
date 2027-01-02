"""Conservative fixed-duration paid animation allocation; no provider calls."""
import hashlib
import json
import os
from decimal import Decimal
from pydantic import BaseModel, Field, model_serializer

from .budget import configured_monthly_limit, dollars_to_micros
from ..animation_planning import scene_seconds


class HailuoVideoSettings(BaseModel):
    provider: str = Field(default='runpod_hailuo',pattern='^runpod_hailuo$')
    price_6s_micros: int = Field(gt=0,le=1_000_000_000_000)
    price_10s_micros: int = Field(gt=0,le=1_000_000_000_000)
    go_fast: bool = True

    @model_serializer(mode='wrap')
    def serialize_legacy_fast(self, handler):
        result=handler(self)
        if self.go_fast: result.pop('go_fast', None)
        return result


def configured_hailuo_video(local_config=None):
    configured_monthly_limit()
    preference=(local_config or {}).get('runpod_video_quality')
    if preference not in (None,'fast','quality'): raise ValueError('Invalid RunPod video quality')
    fast=('true' if preference=='fast' else 'false' if preference=='quality' else os.environ.get('RUNPOD_VIDEO_GO_FAST','true').strip().lower())
    if fast not in ('true','false'): raise ValueError('RUNPOD_VIDEO_GO_FAST must be true or false')
    return HailuoVideoSettings(go_fast=fast=='true',price_6s_micros=dollars_to_micros(os.environ.get('RUNPOD_VIDEO_6S_MAX_COST_USD','0')),
        price_10s_micros=dollars_to_micros(os.environ.get('RUNPOD_VIDEO_10S_MAX_COST_USD','0')))


class RunwayKlingSettings(BaseModel):
    provider: str = Field(default='runway_kling',pattern='^runway_kling$')
    price_6s_micros: int = Field(gt=0,le=1_000_000_000_000)
    price_10s_micros: int = Field(gt=0,le=1_000_000_000_000)
    output_host: str = Field(default='dnznrvs05pmza.cloudfront.net',pattern=r'^[a-z0-9-]{1,63}\.cloudfront\.net$')


def configured_runway_kling():
    configured_monthly_limit()
    return RunwayKlingSettings(price_6s_micros=dollars_to_micros(os.environ.get('RUNWAY_VIDEO_6S_MAX_COST_USD','0')),
        price_10s_micros=dollars_to_micros(os.environ.get('RUNWAY_VIDEO_10S_MAX_COST_USD','0')),
        output_host=os.environ.get('RUNWAY_OUTPUT_HOST') or 'dnznrvs05pmza.cloudfront.net')


def estimate_hailuo(plan,chapter_id:int,revision:int,mode:str,max_seconds:float,max_cost_micros:int,settings:HailuoVideoSettings | RunwayKlingSettings, preferred_scene_ids=None):
    if mode not in ('economy','cinematic','full'):raise ValueError('Unsupported animation mode')
    if isinstance(max_seconds,bool) or not isinstance(max_seconds,(int,float)) or not 0<=max_seconds<=3600:raise ValueError('Invalid animation seconds limit')
    if isinstance(max_cost_micros,bool) or not isinstance(max_cost_micros,int) or not 0<=max_cost_micros<=1_000_000_000_000:raise ValueError('Invalid animation budget')
    seconds_left=Decimal(str(max_seconds));budget_left=max_cost_micros;allocations=[];skipped=[]
    preferred_ids={str(item) for item in (preferred_scene_ids or ())}
    if not preferred_ids.issubset({str(scene.timeline_id) for scene in plan.scenes}):raise ValueError('A selected animation scene is not in the saved plan')
    candidates=sorted(enumerate(plan.scenes),key=lambda pair:(str(pair[1].timeline_id) not in preferred_ids,-pair[1].animation_priority,pair[0]))
    if mode=='economy':candidates=[]
    if mode=='cinematic':candidates=[pair for pair in candidates if pair[1].animation_priority>0 or str(pair[1].timeline_id) in preferred_ids]
    for index,scene in candidates:
        desired=scene_seconds(scene)
        if not scene.animation_prompt.strip() or scene.parallax_mask_asset_id is not None or scene.visual_cuts or scene.visual_effects:
            skipped.append(str(scene.timeline_id));continue
        clips=[];cost=0;allocated=0
        # Bound request count even for an unusually long scene. Full mode can
        # allocate multiple clips; cinematic mode uses one per selected scene.
        while allocated < desired and len(clips) < (20 if mode=='full' else 1):
            preferred=scene.animation_candidate_seconds if not clips and scene.animation_candidate_id else (6 if desired-allocated<=6 else 10)
            choices=[preferred] if not clips and scene.animation_candidate_id else ([6,10] if preferred==6 else [10,6])
            available=[(seconds,0 if not clips and scene.animation_candidate_id else (settings.price_6s_micros if seconds==6 else settings.price_10s_micros))
                       for seconds in choices if seconds<=seconds_left and
                       (0 if not clips and scene.animation_candidate_id else (settings.price_6s_micros if seconds==6 else settings.price_10s_micros))<=budget_left]
            if not available: break
            clip_seconds,clip_cost=available[0]
            clips.append(clip_seconds);allocated+=clip_seconds;cost+=clip_cost
            seconds_left-=clip_seconds;budget_left-=clip_cost
        if not clips:
            skipped.append(str(scene.timeline_id));continue
        allocation={'scene_id':str(scene.timeline_id),'scene_index':index,'priority':scene.animation_priority,
            'estimated_scene_seconds':desired,'allocated_seconds':allocated,'clips':clips,'continuation':'previous_frame',
            'estimated_cost_micros':cost,'partial':desired>allocated}
        if scene.animation_takes:
            allocation['direction_takes']=[take.model_dump(mode='json') for take in scene.animation_takes]
            allocation['timing_note']='Clip directions are resolved against measured speech; within-segment timing is approximate.'
        allocations.append(allocation)
    allocations.sort(key=lambda item:item['scene_index'])
    binding={'chapter_id':chapter_id,'revision':revision,'plan':plan.model_dump(mode='json'),'mode':mode,
             'max_seconds':max_seconds,'max_cost_micros':max_cost_micros,'settings':settings.model_dump(),
             'monthly_limit':configured_monthly_limit(),'allocations':allocations}
    if preferred_ids:binding['preferred_scene_ids']=sorted(preferred_ids)
    token=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'mode':mode,'plan_revision':revision,'estimate_token':token,'allocations':allocations,'skipped_scene_ids':skipped,
        'estimated_seconds':sum(item['allocated_seconds'] for item in allocations),
        'estimated_cost_micros':sum(item['estimated_cost_micros'] for item in allocations),'confirmed_cost_micros':None,
        'generation_available':False,'provider_settings':settings.model_dump(mode='json'),
        'video_quality':('fast' if settings.go_fast else 'quality') if isinstance(settings,HailuoVideoSettings) else None,'note':'Planning only. Full mode can allocate up to 20 fixed 6/10-second clips per scene, using a frame near the end of the previous clip as the next input; continuity is not guaranteed. A longer measured scene holds the last frame. Incompatible effects use a still-image fallback. Provider invoices can exceed estimates.'}
