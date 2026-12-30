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


def test_reference_conditioned_cache_uses_validated_identity(client,tmp_path,monkeypatch):
    import io
    from PIL import Image
    from backend.database.db import Session
    from backend.models import Chapter, CharacterReferenceItem, ImageAsset
    from backend.providers.image import ImageSettings
    monkeypatch.setenv('DIRECTOR_PROVIDER','mock')
    novel=client.post('/api/novels',json={'title':'Reference cost fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':2,'title':'Two','text':'“Go,” Mira said.'}).json()
    path=f"/api/chapters/{chapter['id']}";assert client.post(path+'/analyze').status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    def png(colour):
        data=io.BytesIO();Image.new('RGB',(16,16),colour).save(data,format='PNG');return data.getvalue()
    data=png('red');image=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Reference'},files={'file':('ref.png',data,'image/png')}).json()
    ref=client.post(f"/api/characters/{character['id']}/references",json={'image_asset_id':image['id'],'approved':True,'start_chapter':2}).json()
    settings=ImageSettings(provider='comfyui',url='http://localhost:8188',checkpoint='model.safetensors',price_micros=50)
    with Session() as db:
        stored=db.get(Chapter,chapter['id']);plan=Plan.model_validate_json(stored.plan)
        scene=plan.scenes[0];scene.reference_item_id=ref['id']
        digest=hashlib.sha256(data).hexdigest();key=settings.cache_key(scene.visual_prompt,f"{ref['id']}:{digest}")
        cache=tmp_path/(key+'.png');cache.write_bytes(b'synthetic artwork');cache.with_name(cache.name+'.sha256').write_text(hashlib.sha256(cache.read_bytes()).hexdigest()+'\n')
        def project(regenerated=set()):
            return module.cache_projection(db,stored,plan,settings,{'voice':'system','local_config':{}},{'segments':[]},regenerated,set(),tmp_path)
        result=project();assert result['verified_cached_reference_images']==1 and result['image_savings_micros']==50
        assert project({0})['verified_cached_reference_images']==0
        item=db.get(CharacterReferenceItem,ref['id']);item.approved=0;db.flush()
        assert project()['unavailable_references']==1 and project()['image_savings_micros']==0
        item.autopilot_authorized=1;db.flush()
        assert project()['verified_cached_reference_images']==1
        item.autopilot_authorized=0;item.approved=1;item.start_chapter=3;db.flush()
        assert project()['unavailable_references']==1
        item.start_chapter=2;db.flush()
        image_record=db.get(ImageAsset,image['id'])
        from backend.database.db import ROOT
        original=(ROOT/image_record.path).read_bytes();(ROOT/image_record.path).write_bytes(png('blue'))
        try: assert project()['verified_cached_reference_images']==0
        finally: (ROOT/image_record.path).write_bytes(original)
        cache.write_bytes(b'tampered')
        assert project()['verified_cached_reference_images']==0
        db.rollback()
