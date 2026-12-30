"""Cache projections are advisory and never alter authorization estimates."""
import hashlib
import json
from backend.schemas import Plan, Scene, Segment
from backend.providers.voice import VoiceSettings
from backend.services.costing import cache_projection as module


def test_verified_cache_projection_respects_regeneration_and_corruption(tmp_path,monkeypatch):
    class DB:
        def scalars(self, query): return []
    class Chapter: novel_id=1
    class ImageSettings:
        price_micros=50
        def cache_key(self,prompt,reference): return 'a'*64
    segment=Segment(kind='narration',speaker='Narrator',text='Wind blows.')
    scene=Scene(id='one',chapter_id=1,description='Wind',visual_prompt='Wind',segments=[segment])
    plan=Plan(scenes=[scene]);settings=VoiceSettings(provider='system')
    monkeypatch.setattr(module,'configured_voice_settings',lambda *args:settings)
    key=hashlib.sha256(json.dumps(['speech-v2','en-us',segment.emotion,segment.text],ensure_ascii=False).encode()).hexdigest()
    def cache(name,data):
        path=tmp_path/name;path.write_bytes(data);path.with_name(path.name+'.sha256').write_text(hashlib.sha256(data).hexdigest()+'\n')
    cache(key+'.wav',b'synthetic audio');cache('a'*64+'.png',b'synthetic image')
    quote={'segments':[{'segment_id':str(segment.id),'estimate_micros':30}]}
    def project(images=set(),speech=set()):
        return module.cache_projection(DB(),Chapter(),plan,ImageSettings(),{'voice':'system','local_config':{}},quote,images,speech,tmp_path)
    result=project();assert result['speech_savings_micros']==30 and result['image_savings_micros']==50
    result=project({0},{segment.id});assert result['speech_savings_micros']==result['image_savings_micros']==0
    (tmp_path/(key+'.wav')).write_bytes(b'changed')
    assert project()['speech_savings_micros']==0
