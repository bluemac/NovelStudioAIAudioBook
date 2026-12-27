"""ElevenLabs instant voice cloning. Samples are never stored or logged."""
import json
import os
import re
import httpx
from .http_safety import require_identity_encoding

VOICE_ID=re.compile(r'[A-Za-z0-9_-]{1,88}\Z')

def create_clone(name, samples):
    key=os.environ.get('ELEVENLABS_API_KEY','')
    if not key: raise RuntimeError('ElevenLabs API key is missing')
    files=[('files[]',(filename,data,mime)) for filename,data,mime in samples]
    with httpx.Client(timeout=180,trust_env=False,follow_redirects=False) as client:
        with client.stream('POST','https://api.elevenlabs.io/v1/voices/add',headers={'xi-api-key':key,'Accept-Encoding':'identity'},data={'name':name,'remove_background_noise':'false'},files=files) as response:
            response.raise_for_status(); require_identity_encoding(response,'ElevenLabs')
            result=bytearray()
            for chunk in response.iter_bytes():
                result.extend(chunk)
                if len(result)>1_000_000: raise RuntimeError('Provider response is too large')
    try:
        data=json.loads(result)
        voice=data['voice_id']; verification=data['requires_verification']
        if not isinstance(voice,str) or not VOICE_ID.fullmatch(voice) or not isinstance(verification,bool): raise ValueError()
        return voice,verification
    except (TypeError,ValueError,KeyError) as exc:
        raise RuntimeError('Provider returned an invalid voice response') from exc
