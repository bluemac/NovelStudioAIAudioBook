"""Offline reference control checks; the test client uses an isolated database."""
import io
from PIL import Image
from backend.database.db import Session
from backend.models import Character, Chapter
from backend.schemas import Plan, Scene, Segment
from backend.services.autopilot.production import preferred_character_reference


def test_primary_reference_is_scoped_and_preserves_other_approved_items(client):
    novel=client.post('/api/novels',json={'title':'Primary appearance fixture'}).json()
    character=client.post(f"/api/novels/{novel['id']}/characters",json={'name':'Mira'}).json()
    chapters=[client.post(f"/api/novels/{novel['id']}/chapters",json={'number':n,'title':f'Chapter {n}','text':'Mira walked home.'}).json() for n in (1,2)]
    image=io.BytesIO();Image.new('RGB',(64,64),'blue').save(image,format='PNG')
    def upload(name):
        return client.post(f"/api/novels/{novel['id']}/images",data={'name':name},files={'file':('x.png',image.getvalue(),'image/png')}).json()['id']
    base=f"/api/characters/{character['id']}/references"
    a=client.post(base,json={'image_asset_id':upload('First'),'approved':True,'start_chapter':1}).json()
    b=client.post(base,json={'image_asset_id':upload('Second'),'approved':True,'start_chapter':2}).json()
    select=f"/api/characters/{character['id']}/primary-reference"
    assert client.put(select,json={'item_id':b['id'],'expected_revision':99}).status_code==409
    assert client.put(select,json={'item_id':b['id'],'expected_revision':b['revision']}).status_code==200
    saved=client.get(base).json();assert all(item['approved'] for item in saved)
    assert [item['id'] for item in saved if item['is_primary']]==[b['id']]
    with Session() as db:
        c=db.get(Character,character['id'])
        assert preferred_character_reference(db,c,db.get(Chapter,chapters[0]['id'])).id==a['id']
        assert preferred_character_reference(db,c,db.get(Chapter,chapters[1]['id'])).id==b['id']


def test_affected_scenes_use_known_character_identity_and_reference_range(client):
    novel=client.post('/api/novels',json={'title':'Affected scene fixture'}).json()
    mira=client.post(f"/api/novels/{novel['id']}/characters",json={'name':'Mira'}).json()
    client.post(f"/api/novels/{novel['id']}/characters",json={'name':'Rowan'})
    assert client.post(f"/api/characters/{mira['id']}/aliases",json={'name':'M','known_from':2}).status_code==201
    for n in (1,2,3):
        chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':n,'title':f'C{n}','text':'An original scene.'}).json()
        plan=Plan(scenes=[Scene(id='one',chapter_id=chapter['id'],description='Scene',visual_prompt='Landscape',characters=['M' if n==2 else 'Rowan'],segments=[Segment(kind='narration',speaker='Narrator',text='An original scene.')])])
        assert client.put(f"/api/chapters/{chapter['id']}/plan",json=plan.model_dump(mode='json')).status_code==200
    image=io.BytesIO();Image.new('RGB',(64,64),'green').save(image,format='PNG')
    image_id=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Portrait'},files={'file':('p.png',image.getvalue(),'image/png')}).json()['id']
    ref=client.post(f"/api/characters/{mira['id']}/references",json={'image_asset_id':image_id,'approved':True,'start_chapter':2,'end_chapter':2}).json()
    result=client.get(f"/api/characters/{mira['id']}/affected-scenes",params={'reference_id':ref['id']})
    assert result.status_code==200,result.text
    assert [item['chapter_number'] for item in result.json()['scenes']]==[2]
    assert result.json()['unavailable_chapter_ids']==[]


def test_reference_batch_prepares_only_selected_scenes_atomically(client,monkeypatch):
    monkeypatch.setenv('IMAGE_PROVIDER','comfyui')
    novel=client.post('/api/novels',json={'title':'Reference batch fixture'}).json()
    char=client.post(f"/api/novels/{novel['id']}/characters",json={'name':'Mira'}).json()
    chapters=[];scenes=[]
    for number in (1,2):
        chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':number,'title':f'C{number}','text':'Mira walked home.'}).json()
        scene=Scene(id='one',chapter_id=chapter['id'],description='Mira',visual_prompt='A road',characters=['Mira'],segments=[Segment(kind='narration',speaker='Narrator',text='Mira walked home.')])
        assert client.put(f"/api/chapters/{chapter['id']}/plan",json=Plan(scenes=[scene]).model_dump(mode='json')).status_code==200
        chapters.append(chapter['id']);scenes.append(str(scene.timeline_id))
    image=io.BytesIO();Image.new('RGB',(64,64),'blue').save(image,format='PNG')
    image_id=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Portrait'},files={'file':('p.png',image.getvalue(),'image/png')}).json()['id']
    ref=client.post(f"/api/characters/{char['id']}/references",json={'image_asset_id':image_id,'approved':True,'start_chapter':1}).json()
    path=f"/api/characters/{char['id']}/references/{ref['id']}/prepare-batch"
    selections=[{'chapter_id':cid,'expected_revision':1,'scene_ids':[scene_id]} for cid,scene_id in zip(chapters,scenes)]
    invalid=client.post(path,json={'expected_reference_revision':ref['revision'],'chapters':[selections[0],{**selections[1],'expected_revision':99}]})
    assert invalid.status_code==409
    for cid in chapters: assert client.get(f'/api/chapters/{cid}/plan-revisions').json()['current_revision']==1
    result=client.post(path,json={'expected_reference_revision':ref['revision'],'chapters':selections})
    assert result.status_code==200,result.text
    for cid in chapters:
        saved=client.get(f'/api/chapters/{cid}').json()
        assert saved['plan_revision']==2 and Plan.model_validate_json(saved['plan']).scenes[0].reference_item_id==ref['id']
