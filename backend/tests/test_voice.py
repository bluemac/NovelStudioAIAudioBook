from backend.providers import media
import pytest


def test_identical_voice_previews_are_generated_once_concurrently(client,monkeypatch,tmp_path):
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor
    from backend.api import main
    monkeypatch.setattr(main,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Voice preview'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    calls=[];entered=threading.Event()
    def synthesize(text,voice,path,**kwargs):
        calls.append(1);entered.set();time.sleep(.3);path.write_bytes(b'simulated audio')
    monkeypatch.setattr(main,'speech',synthesize)
    url=f"/api/characters/{character['id']}/voice-preview"
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(client.get,url)
        assert entered.wait(5)
        second=pool.submit(client.get,url)
        responses=[first.result(timeout=5),second.result(timeout=5)]
    assert [response.status_code for response in responses]==[200,200]
    assert all(response.content==b'simulated audio' for response in responses)
    assert calls==[1]


@pytest.mark.parametrize('damage',['changed','missing'])
def test_voice_preview_cache_damage_requires_explicit_regeneration(client,monkeypatch,tmp_path,damage):
    from backend.api import main
    monkeypatch.setattr(main,'ROOT',tmp_path)
    novel=client.post('/api/novels',json={'title':'Voice preview recovery'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    calls=[]
    def synthesize(text,voice,path,**kwargs): calls.append(1);path.write_bytes(b'simulated audio')
    monkeypatch.setattr(main,'speech',synthesize)
    url=f"/api/characters/{character['id']}/voice-preview"
    assert client.get(url).status_code==200
    path=next((tmp_path/'cache').glob('*.wav'))
    if damage=='changed': path.write_bytes(b'changed')
    else: path.unlink()
    response=client.get(url)
    assert response.status_code==409 and 'reset the voice preview' in response.text
    assert calls==[1]
    assert client.delete(url).status_code==204
    assert client.get(url).content==b'simulated audio' and calls==[1,1]

def test_local_delivery_controls_do_not_change_spoken_text(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(media.shutil, 'which', lambda executable: '/usr/bin/espeak-ng' if executable == 'espeak-ng' else None)
    monkeypatch.setattr(media, '_speech_process', lambda command, text, check: calls.append((command, {'input':text})))
    media.speech('Keep the gate closed.', 'en-us', tmp_path / 'voice.wav', 'whispering')
    command, options = calls[0]
    assert options['input'] == 'Keep the gate closed.'
    assert '--stdin' in command and command[command.index('-a') + 1] == '45'
    assert 'whispering' not in options['input']
    media.speech('Keep the gate closed.', 'en-us', tmp_path / 'faster.wav', 'whispering', speed=1.2)
    faster_command, faster_options = calls[1]
    assert int(faster_command[faster_command.index('-s') + 1]) > int(command[command.index('-s') + 1])
    assert faster_options['input'] == options['input']

def test_local_speech_cancellation_terminates_child_and_removes_partial_output(monkeypatch, tmp_path):
    import subprocess
    import pytest
    output=tmp_path/'partial.wav'
    class Process:
        killed=False
        def __init__(self,*args,**kwargs): output.write_bytes(b'partial')
        def communicate(self,input=None,timeout=None):
            if timeout: raise subprocess.TimeoutExpired('espeak-ng',timeout)
        def poll(self): return -9 if self.killed else None
        def kill(self): self.killed=True
    process=Process()
    monkeypatch.setattr(media.shutil,'which',lambda executable:'/usr/bin/espeak-ng' if executable=='espeak-ng' else None)
    monkeypatch.setattr(media.subprocess,'Popen',lambda *args,**kwargs:process)
    checks=iter([None,RuntimeError('cancelled')])
    def check():
        error=next(checks)
        if error: raise error
    with pytest.raises(RuntimeError,match='cancelled'):
        media.speech('Text','en-us',output,check_cancel=check)
    assert process.killed and not output.exists()

def test_local_speech_failure_removes_partial_output(monkeypatch, tmp_path):
    import pytest
    output=tmp_path/'partial.wav'
    class Process:
        returncode=1
        def __init__(self,*args,**kwargs): output.write_bytes(b'partial')
        def communicate(self,input=None,timeout=None): return None,None
        def poll(self): return 1
    monkeypatch.setattr(media.shutil,'which',lambda executable:'/usr/bin/espeak-ng' if executable=='espeak-ng' else None)
    monkeypatch.setattr(media.subprocess,'Popen',Process)
    with pytest.raises(RuntimeError,match='failed'):
        media.speech('Text','en-us',output)
    assert not output.exists()


def test_emotional_voice_previews_use_separate_caches_and_do_not_change_text(client, monkeypatch, tmp_path):
    from backend.api import main
    monkeypatch.setattr(main, 'ROOT', tmp_path)
    novel = client.post('/api/novels', json={'title':'Preview delivery'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    character = client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    calls = []
    def synthesize(text, voice, path, **kwargs):
        calls.append((text, kwargs.get('emotion')))
        path.write_bytes(b'simulated audio')
    monkeypatch.setattr(main, 'speech', synthesize)
    url = f"/api/characters/{character['id']}/voice-preview"
    assert client.get(url).status_code == 200
    assert client.get(url, params={'emotion':'whispering'}).status_code == 200
    assert client.get(url, params={'emotion':'whispering'}).status_code == 200
    assert len(calls) == 2 and calls[0][0] == calls[1][0]
    assert calls[0][1] == 'neutral' and calls[1][1] == 'whispering'
    assert client.get(url, params={'emotion':'unknown'}).status_code == 422
    assert client.delete(url, params={'emotion':'whispering'}).status_code == 204
    assert client.get(url).status_code == 200 and len(calls) == 2
    assert client.get(url, params={'emotion':'whispering'}).status_code == 200 and len(calls) == 3


def test_emotional_preview_passes_delivery_to_configured_local_provider(client, monkeypatch, tmp_path):
    from backend.api import main
    monkeypatch.setattr(main, 'ROOT', tmp_path)
    monkeypatch.setenv('VOICE_PROVIDER', 'local_http')
    monkeypatch.setenv('VOICE_LOCAL_URL', 'http://localhost:9911')
    monkeypatch.setenv('VOICE_LOCAL_MODEL_REVISION', 'preview-test')
    seen = []
    class Provider:
        def synthesize(self, text, voice, output, emotion, speed, check):
            seen.append((text, emotion)); output.write_bytes(b'simulated audio')
    monkeypatch.setattr(main, 'voice_provider', lambda settings: Provider())
    novel = client.post('/api/novels', json={'title':'Local delivery'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    character = client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    response = client.get(f"/api/characters/{character['id']}/voice-preview", params={'emotion':'fear'})
    assert response.status_code == 200
    assert seen == [('I am Mira. This is a preview of my voice.', 'fear')]
