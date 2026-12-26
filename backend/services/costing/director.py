"""Bounded, configurable estimates for Runpod indexed analysis; no network calls."""
import hashlib
import json
import os
from pydantic import BaseModel, Field

from ...providers.director import OfflineDirector, indexed_batches
from ...providers.runpod_director import RunpodDirector
from .budget import configured_monthly_limit, dollars_to_micros

MAX_BATCHES=100
MAX_MICROS=1_000_000_000_000


class DirectorPricing(BaseModel):
    input_micros_per_million_tokens: int = Field(gt=0,le=MAX_MICROS)
    output_micros_per_million_tokens: int = Field(gt=0,le=MAX_MICROS)


def configured_runpod_director(local_config=None):
    local_config=local_config or {}
    try: max_tokens=int(os.environ.get('RUNPOD_DIRECTOR_MAX_TOKENS',''))
    except ValueError as exc: raise ValueError('Set a valid Runpod Director output token limit') from exc
    director=RunpodDirector(local_config.get('runpod_director_endpoint_id') or os.environ.get('RUNPOD_DIRECTOR_ENDPOINT_ID',''),local_config.get('runpod_director_model') or os.environ.get('RUNPOD_DIRECTOR_MODEL',''),max_tokens)
    pricing=DirectorPricing(input_micros_per_million_tokens=dollars_to_micros(os.environ.get('RUNPOD_DIRECTOR_INPUT_USD_PER_MILLION_TOKENS','0')),
        output_micros_per_million_tokens=dollars_to_micros(os.environ.get('RUNPOD_DIRECTOR_OUTPUT_USD_PER_MILLION_TOKENS','0')))
    configured_monthly_limit()
    return director,pricing

def configured_openai_director():
    from ...providers.openai_director import OpenAIDirector
    try: max_tokens=int(os.environ.get('OPENAI_DIRECTOR_MAX_TOKENS',''))
    except ValueError as exc: raise ValueError('Set a valid OpenAI Director output token limit') from exc
    director=OpenAIDirector(os.environ.get('OPENAI_DIRECTOR_MODEL',''),max_tokens)
    pricing=DirectorPricing(input_micros_per_million_tokens=dollars_to_micros(os.environ.get('OPENAI_DIRECTOR_INPUT_USD_PER_MILLION_TOKENS','0')),
        output_micros_per_million_tokens=dollars_to_micros(os.environ.get('OPENAI_DIRECTOR_OUTPUT_USD_PER_MILLION_TOKENS','0')))
    configured_monthly_limit()
    return director,pricing


def configured_anthropic_director():
    from ...providers.anthropic_director import AnthropicDirector
    try: max_tokens=int(os.environ.get('ANTHROPIC_DIRECTOR_MAX_TOKENS',''))
    except ValueError as exc: raise ValueError('Set a valid Anthropic Director output token limit') from exc
    director=AnthropicDirector(os.environ.get('ANTHROPIC_DIRECTOR_MODEL',''),max_tokens)
    pricing=DirectorPricing(input_micros_per_million_tokens=dollars_to_micros(os.environ.get('ANTHROPIC_DIRECTOR_INPUT_USD_PER_MILLION_TOKENS','0')),
        output_micros_per_million_tokens=dollars_to_micros(os.environ.get('ANTHROPIC_DIRECTOR_OUTPUT_USD_PER_MILLION_TOKENS','0')))
    configured_monthly_limit()
    return director,pricing


def estimate_runpod_director(chapter_id: int, text: str, style: str, context: list[dict], director: RunpodDirector, pricing: DirectorPricing):
    plan=OfflineDirector().analyze(chapter_id,text,style,context)
    batches=[];estimated=0;input_units=0
    for inputs in indexed_batches(plan):
        if len(batches)>=MAX_BATCHES: raise ValueError('Split the chapter into fewer analysis requests')
        payload=director.request_payload(inputs,style,context)
        # UTF-8 byte count is a conservative proxy for many tokenizers, not a
        # guaranteed token bound. Provider billing and infrastructure vary.
        units=len(json.dumps({'messages':payload['messages'],'system':payload.get('system','')},ensure_ascii=False,separators=(',',':')).encode('utf-8'))
        amount=(units*pricing.input_micros_per_million_tokens+999999)//1000000
        amount+=(director.max_tokens*pricing.output_micros_per_million_tokens+999999)//1000000
        estimated+=amount;input_units+=units
        if estimated>MAX_MICROS: raise ValueError('Director estimate is too large')
        batches.append(hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode()).hexdigest())
    binding={'chapter_id':chapter_id,'endpoint':director.endpoint_id,'model':director.model,'max_tokens':director.max_tokens,
        'pricing':pricing.model_dump(),'batches':batches,'source_sha256':hashlib.sha256(text.encode('utf-8')).hexdigest(),
        'estimate_micros':estimated,'monthly_limit':configured_monthly_limit()}
    digest=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'estimate_token':digest,'estimated_micros':estimated,'request_count':len(batches),
            'estimated_input_units':input_units,'max_output_tokens':len(batches)*director.max_tokens,
            'monthly_limit_micros':binding['monthly_limit']}, batches
