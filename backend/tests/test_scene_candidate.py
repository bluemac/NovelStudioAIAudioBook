"""Offline standalone candidate tests with a synthetic provider."""
from uuid import uuid4
from PIL import Image
from backend.schemas import Plan, Scene, Segment
from backend.providers import image as image_module


def test_scene_candidate_requires_review_and_prevents_duplicate_submission(client,monkeypatch):
    calls=[]
    class Provider:
        def generate(self,prompt,output,check,**kwargs):
            calls.append(prompt);Image.new('RGB',(64,64),'purple').save(output,format='PNG')
    monkeypatch.setattr(image_module,'image_provider',lambda settings:Provider())
    novel=client.post('/api/novels',json={'title':'Candidate fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Mira watches.'}).json()
    scene=Scene(id='one',chapter_id=chapter['id'],description='Watch',visual_prompt='A moonlit watchtower',segments=[Segment(kind='narration',speaker='Narrator',text='Mira watches.')])
    path=f"/api/chapters/{chapter['id']}"
    assert client.put(path+'/plan',json=Plan(scenes=[scene]).model_dump(mode='json')).status_code==200
    token=str(uuid4());body={'scene_id':str(scene.timeline_id),'expected_revision':1}
    result=client.post(path+'/scene-candidates',json=body,headers={'Idempotency-Key':token})
    assert result.status_code==201,result.text
    assert result.json()['status']=='completed' and result.json()['provider']=='mock'
    assert client.get(f'/api/scene-candidates/{token}').json()['asset_id']==result.json()['asset_id']
    assert client.post(path+'/scene-candidates',json=body,headers={'Idempotency-Key':token}).status_code==409
    assert len(calls)==1
    saved=client.get(path).json()
    assert Plan.model_validate_json(saved['plan']).scenes[0].image_asset_id is None


def test_standalone_candidate_never_dispatches_paid_provider(client,monkeypatch):
    for key,value in {'IMAGE_PROVIDER':'openai','OPENAI_IMAGE_MODEL':'fixture','OPENAI_IMAGE_MAX_COST_USD':'0.05','MONTHLY_BUDGET_USD':'5'}.items():monkeypatch.setenv(key,value)
    calls=[];monkeypatch.setattr(image_module,'image_provider',lambda settings:calls.append(settings))
    novel=client.post('/api/novels',json={'title':'Paid candidate guard'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A bell rings.'}).json()
    scene=Scene(id='one',chapter_id=chapter['id'],description='Bell',visual_prompt='Bell',segments=[Segment(kind='narration',speaker='Narrator',text='A bell rings.')])
    path=f"/api/chapters/{chapter['id']}"
    assert client.put(path+'/plan',json=Plan(scenes=[scene]).model_dump(mode='json')).status_code==200
    result=client.post(path+'/scene-candidates',json={'scene_id':str(scene.timeline_id),'expected_revision':1},headers={'Idempotency-Key':str(uuid4())})
    assert result.status_code==403 and not calls
