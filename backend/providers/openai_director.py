"""Opt-in OpenAI Chat Completions transport for indexed Director annotations.

The caller must reserve and authorize each request. Transport failures are never
reposted automatically; model output is validated before it reaches a plan.
"""
import json
import os
import httpx
from pydantic import ValidationError

from .director import IndexedAnnotations, bounded_response_body
from ..services.visual_style import is_live_action
from .runpod_director import RunpodDirector
from ..services.costing.budget import paid_generation_enabled


class OpenAIDirector(RunpodDirector):
    credential_env='OPENAI_API_KEY'

    def __init__(self, model: str, max_tokens: int, authorize=None):
        if not isinstance(model,str) or not model.strip() or len(model)>200 or any(ord(ch)<32 for ch in model):
            raise ValueError('Set a valid OpenAI Director model')
        if isinstance(max_tokens,bool) or not isinstance(max_tokens,int) or not 1<=max_tokens<=8192:
            raise ValueError('OpenAI Director output limit must be 1 to 8192 tokens')
        self.endpoint_id='openai-chat-v1';self.model=model;self.max_tokens=max_tokens;self.authorize=authorize;self.mode='indexed'

    def request_payload(self, inputs, style, context):
        payload=super().request_payload(inputs,style,context)
        payload.pop('temperature',None)
        payload['max_completion_tokens']=payload.pop('max_tokens')
        # JSON mode alone does not specify the required annotation keys.  Use a
        # strict, compact schema so a successful response can be validated.
        def obj(properties):
            return {'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}
        string={'type':'string'}
        segment=obj({'index':{'type':'integer'},'speaker':string,'emotion':string,
                     'kind':{'type':'string','enum':['narration','dialogue','thought']}})
        fact=obj({'category':{'type':'string','enum':['character','relationship','appearance','clothing','injury','personality','development','ability','weapon','creature','location','object','event']},
                  'subject':string,'content':string,'excerpt':string})
        scene=obj({'index':{'type':'integer'},'description':string,'location':string,
                   'characters':{'type':'array','items':string},'visual_prompt':string,'music_mood':string,
                   'animation_prompt':string,'camera':string,'sound_effects':{'type':'array','items':string},
                   'animation_priority':{'type':'integer'},'segments':{'type':'array','items':segment},
                   'facts':{'type':'array','items':fact}})
        if is_live_action(style):
            beat=obj({'segment_index':{'type':'integer'},'excerpt':string,'motion_prompt':string})
            scene['properties']['motion_beats']={'type':'array','items':beat}
            scene['required'].append('motion_beats')
        payload['response_format']={'type':'json_schema','json_schema':{'name':'director_annotations','strict':True,
            'schema':obj({'scenes':{'type':'array','items':scene}})}}
        return payload

    def annotate(self, inputs, style, context) -> IndexedAnnotations:
        if not paid_generation_enabled():raise RuntimeError('Paid Director generation is disabled')
        if self.authorize is None:raise RuntimeError('A reserved Director request is required')
        key=os.environ.get(self.credential_env,'')
        if not key:raise RuntimeError('OpenAI credential is not configured on the backend')
        payload=self.request_payload(inputs,style,context)
        if self.authorize(payload) is not True:raise RuntimeError('Paid Director request was not authorized')
        with httpx.Client(timeout=600,trust_env=False,follow_redirects=False) as client:
            with client.stream('POST','https://api.openai.com/v1/chat/completions',
                headers={'Authorization':'Bearer '+key,'Accept-Encoding':'identity'},json=payload) as response:
                response.raise_for_status();body=bounded_response_body(response)
        try:
            content=json.loads(body)['choices'][0]['message']['content']
            if not isinstance(content,str):raise ValueError('Missing annotation content')
            return IndexedAnnotations.model_validate_json(content)
        except (KeyError,IndexError,TypeError,ValueError,ValidationError) as exc:
            raise ValueError('OpenAI Director returned invalid structured annotations') from exc
