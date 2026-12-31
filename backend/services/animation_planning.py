"""Deterministic, non-generating animation estimates and scene allocation."""
import hashlib
import json
import math
from decimal import Decimal, ROUND_CEILING
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field
from ..schemas import Plan

class AnimationEstimateRequest(BaseModel):
    mode: Literal['economy', 'cinematic', 'full'] = 'economy'
    max_seconds: float = Field(default=0, ge=0, le=3600, allow_inf_nan=False)
    max_cost_micros: int = Field(default=0, ge=0, le=1000000000000)
    price_per_second_micros: int = Field(default=0, ge=0, le=1000000000)
    expected_plan_revision: int = Field(ge=0)
    preferred_scene_ids: list[UUID] = Field(default_factory=list, max_length=100)


def scene_seconds(scene) -> float:
    if scene.target_duration is not None: return scene.target_duration
    if math.isfinite(scene.estimated_duration) and scene.estimated_duration > 0: return scene.estimated_duration
    # Estimate only. The worker must use probed audio duration before any future generation.
    words = sum(len(segment.text.split()) for segment in scene.segments)
    return max(1.0, words / 2.5 + sum(segment.pause_after for segment in scene.segments[:-1]))


def estimate(plan: Plan, chapter_id: int, revision: int, request: AnimationEstimateRequest) -> dict:
    price = request.price_per_second_micros
    seconds_left = Decimal(str(request.max_seconds))
    budget_left = Decimal(request.max_cost_micros)
    allocations = []
    # A zero price is explicitly an assumed local service, never proof that a service is free.
    preferred = set(request.preferred_scene_ids)
    if not preferred.issubset({scene.timeline_id for scene in plan.scenes}): raise ValueError('A selected animation scene is not in the saved plan')
    candidates = sorted(enumerate(plan.scenes), key=lambda pair: (pair[1].timeline_id not in preferred, -pair[1].animation_priority, pair[0]))
    if request.mode == 'cinematic': candidates = [pair for pair in candidates if pair[1].animation_priority > 0 or pair[1].timeline_id in preferred]
    if request.mode == 'economy': candidates = []
    for index, scene in candidates:
        desired = Decimal(str(scene_seconds(scene)))
        available = min(desired, seconds_left)
        if price: available = min(available, budget_left / price)
        # Quantize down so displayed and reserved seconds never exceed limits.
        available = available.quantize(Decimal('0.001'), rounding='ROUND_DOWN')
        if available <= 0: continue
        cost = int((available * price).to_integral_value(rounding=ROUND_CEILING))
        if cost > budget_left: continue
        allocations.append({'scene_id':str(scene.timeline_id), 'scene_index':index, 'priority':scene.animation_priority,
                            'estimated_scene_seconds':float(desired), 'allocated_seconds':float(available),
                            'estimated_cost_micros':cost, 'partial':available < desired})
        seconds_left -= available; budget_left -= cost
    allocations.sort(key=lambda x:x['scene_index'])
    request_data=request.model_dump(mode='json',exclude={'preferred_scene_ids'})
    if preferred: request_data['preferred_scene_ids']=sorted(str(item) for item in preferred)
    payload={'chapter_id':chapter_id,'plan_revision':revision,'plan':plan.model_dump(mode='json'), 'request':request_data}
    token=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'mode':request.mode, 'plan_revision':revision, 'estimate_token':token, 'allocations':allocations,
            'estimated_seconds':sum(item['allocated_seconds'] for item in allocations),
            'estimated_cost_micros':sum(item['estimated_cost_micros'] for item in allocations),
            'confirmed_cost_micros':None, 'generation_available':request.mode=='economy',
            'note':'Planning only. Durations are estimates, not measured speech or a provider quote; no generative provider is enabled.'}
