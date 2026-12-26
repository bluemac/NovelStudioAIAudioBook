"""Opt-in Anthropic Messages transport for indexed Director annotations."""
import json
import os
import httpx
from pydantic import ValidationError
from .director import IndexedAnnotations, bounded_response_body
from .openai_director import OpenAIDirector
from ..services.costing.budget import paid_generation_enabled

class AnthropicDirector(OpenAIDirector):
    credential_env='ANTHROPIC_API_KEY'

    def __init__(self,model,max_tokens,authorize=None):
        super().__init__(model,max_tokens,authorize)
        self.endpoint_id='anthropic-messages-v1'

    def request_payload(self,inputs,style,context):
        source=super().request_payload(inputs,style,context)
        return {'model':self.model,'max_tokens':self.max_tokens,'system':source['messages'][0]['content'],
                'messages':[source['messages'][1]]}

    def annotate(self,inputs,style,context):
        if not paid_generation_enabled():raise RuntimeError('Paid Director generation is disabled')
        if self.authorize is None:raise RuntimeError('A reserved Director request is required')
        key=os.environ.get(self.credential_env,'')
        if not key:raise RuntimeError('Anthropic credential is not configured on the backend')
        payload=self.request_payload(inputs,style,context)
        if self.authorize(payload) is not True:raise RuntimeError('Paid Director request was not authorized')
        with httpx.Client(timeout=600,trust_env=False,follow_redirects=False) as client:
            with client.stream('POST','https://api.anthropic.com/v1/messages',headers={'x-api-key':key,
                'anthropic-version':'2023-06-01','Accept-Encoding':'identity'},json=payload) as response:
                response.raise_for_status();body=bounded_response_body(response)
        try:
            blocks=json.loads(body)['content']
            text=''.join(block['text'] for block in blocks if block.get('type')=='text' and isinstance(block.get('text'),str))
            return IndexedAnnotations.model_validate_json(text)
        except (KeyError,IndexError,TypeError,ValueError,ValidationError,AttributeError) as exc:
            raise ValueError('Anthropic Director returned invalid structured annotations') from exc
