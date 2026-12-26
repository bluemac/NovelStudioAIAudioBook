import base64
import json
import pytest
from backend.providers.openai_realtime_speech import OpenAIRealtimeSpeech

class Socket:
    def __init__(self,transcript='Hello there.',status='completed'):
        self.events=iter([{'type':'session.updated'}, {'type':'response.output_audio.delta','delta':base64.b64encode(b'\0\0'*240).decode()},
                          {'type':'response.output_audio_transcript.done','transcript':transcript}, {'type':'response.done','response':{'status':status}}])
        self.sent=[]
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def send(self,value):self.sent.append(json.loads(value))
    def recv(self,timeout):return json.dumps(next(self.events))

def test_realtime_speech_requires_approval_and_validates_transcript(monkeypatch,tmp_path):
    monkeypatch.setenv('NOVELSTUDIO_ENABLE_PAID_GENERATION','true');monkeypatch.setenv('OPENAI_API_KEY','fixture')
    calls=[];socket=Socket()
    def connector(url,**kwargs):calls.append((url,kwargs));return socket
    provider=OpenAIRealtimeSpeech()
    with pytest.raises(RuntimeError,match='reservation'):
        provider.synthesize('Hello there.','coral',tmp_path/'denied.wav',lambda:None,authorize=lambda:False,connector=connector)
    assert not calls
    provider.synthesize('Hello there.','coral',tmp_path/'test.wav',lambda:None,authorize=lambda:True,connector=connector)
    assert (tmp_path/'test.wav').read_bytes().startswith(b'RIFF')
    assert calls[0][0].startswith('wss://api.openai.com/v1/realtime?')
    assert [event['type'] for event in socket.sent]==['session.update','conversation.item.create','response.create']
    mismatch=Socket('Different words.')
    with pytest.raises(RuntimeError,match='does not match'):
        provider.synthesize('Hello there.','coral',tmp_path/'mismatch.wav',lambda:None,authorize=lambda:True,connector=lambda *args,**kwargs:mismatch)
    assert not (tmp_path/'mismatch.wav').exists()

def test_realtime_speech_disabled_never_connects(monkeypatch,tmp_path):
    monkeypatch.delenv('NOVELSTUDIO_ENABLE_PAID_GENERATION',raising=False)
    with pytest.raises(RuntimeError,match='disabled'):
        OpenAIRealtimeSpeech().synthesize('Hello.','coral',tmp_path/'test.wav',lambda:None,authorize=lambda:True,connector=lambda *a,**k:pytest.fail('must not connect'))
