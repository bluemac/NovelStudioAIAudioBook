"""Conservative RunPod Hailuo animation allocation; no provider calls."""
import hashlib
import json
import os
from decimal import Decimal
from pydantic import BaseModel, Field

from .budget import configured_monthly_limit, dollars_to_micros
from ..animation_planning import scene_seconds


class HailuoVideoSettings(BaseModel):
    provider: str = Field(default='runpod_hailuo',pattern='^runpod_hailuo$')
    price_6s_micros: int = Field(gt=0,le=1_000_000_000_000)
    price_10s_micros: int = Field(gt=0,le=1_000_000_000_000)


def configured_hailuo_video():
    configured_monthly_limit()
    return HailuoVideoSettings(price_6s_micros=dollars_to_micros(os.environ.get('RUNPOD_VIDEO_6S_MAX_COST_USD','0')),
        price_10s_micros=dollars_to_micros(os.environ.get('RUNPOD_VIDEO_10S_MAX_COST_USD','0')))


def estimate_hailuo(plan,chapter_id:int,revision:int,mode:str,max_seconds:float,max_cost_micros:int,settings:HailuoVideoSettings):
    if mode not in ('economy','cinematic','full'):raise ValueError('Unsupported animation mode')
    if isinstance(max_seconds,bool) or not isinstance(max_seconds,(int,float)) or not 0<=max_seconds<=3600:raise ValueError('Invalid animation seconds limit')
    if isinstance(max_cost_micros,bool) or not isinstance(max_cost_micros,int) or not 0<=max_cost_micros<=1_000_000_000_000:raise ValueError('Invalid animation budget')
    seconds_left=Decimal(str(max_seconds));budget_left=max_cost_micros;allocations=[];skipped=[]
    candidates=sorted(enumerate(plan.scenes),key=lambda pair:(-pair[1].animation_priority,pair[0]))
    if mode=='economy':candidates=[]
    if mode=='cinematic':candidates=[pair for pair in candidates if pair[1].animation_priority>0]
    for index,scene in candidates:
        desired=scene_seconds(scene)
        if not scene.animation_prompt.strip() or scene.parallax_mask_asset_id is not None or scene.visual_cuts or scene.visual_effects:
            skipped.append(str(scene.timeline_id));continue
        preferred=6 if desired<=6 else 10
        choices=[preferred] if preferred==6 else [10,6]
        available=[(seconds,settings.price_6s_micros if seconds==6 else settings.price_10s_micros)
                   for seconds in choices if seconds<=seconds_left and
                   (settings.price_6s_micros if seconds==6 else settings.price_10s_micros)<=budget_left]
        if not available:
            skipped.append(str(scene.timeline_id));continue
        clip_seconds,cost=available[0]
        allocations.append({'scene_id':str(scene.timeline_id),'scene_index':index,'priority':scene.animation_priority,
            'estimated_scene_seconds':desired,'allocated_seconds':clip_seconds,'estimated_cost_micros':cost,'partial':desired>clip_seconds})
        seconds_left-=clip_seconds;budget_left-=cost
    allocations.sort(key=lambda item:item['scene_index'])
    binding={'chapter_id':chapter_id,'revision':revision,'plan':plan.model_dump(mode='json'),'mode':mode,
             'max_seconds':max_seconds,'max_cost_micros':max_cost_micros,'settings':settings.model_dump(),
             'monthly_limit':configured_monthly_limit(),'allocations':allocations}
    token=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'mode':mode,'plan_revision':revision,'estimate_token':token,'allocations':allocations,'skipped_scene_ids':skipped,
        'estimated_seconds':sum(item['allocated_seconds'] for item in allocations),
        'estimated_cost_micros':sum(item['estimated_cost_micros'] for item in allocations),'confirmed_cost_micros':None,
        'generation_available':False,'note':'Planning only. Fixed 6/10 second clips; longer measured scenes hold the final frame after the clip. Incompatible scene effects use a still-image fallback. Provider invoices can exceed estimates.'}
