"""Paid creative proposals are review-only and never contact a provider in tests."""
from uuid import uuid4
from backend.services.creative_edit import CreativeProposal


def test_paid_creative_approval_recovery_and_plan_preservation(client, monkeypatch):
    from backend.services import creative_edit
    from backend.database.db import Session
    from backend.models import PaidDirectorAttempt, PaidCreativeProposal
    for key, value in {'DIRECTOR_PROVIDER':'openai', 'OPENAI_API_KEY':'fixture',
        'OPENAI_DIRECTOR_MODEL':'fixture-model', 'OPENAI_DIRECTOR_MAX_TOKENS':'512',
        'OPENAI_DIRECTOR_INPUT_USD_PER_MILLION_TOKENS':'1', 'OPENAI_DIRECTOR_OUTPUT_USD_PER_MILLION_TOKENS':'2',
        'MONTHLY_BUDGET_USD':'5', 'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true'}.items(): monkeypatch.setenv(key,value)
    calls=[]
    def provider(payload):
        calls.append(payload)
        return CreativeProposal(visual_prompt='Blue moonlight')
    monkeypatch.setattr(creative_edit,'request_openai_creative',provider)
    novel=client.post('/api/novels',json={'title':'Original fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'The gate opens.'}).json()
    monkeypatch.setenv('DIRECTOR_PROVIDER','mock')
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    monkeypatch.setenv('DIRECTOR_PROVIDER','openai')
    path=f"/api/chapters/{chapter['id']}";revision=client.get(path+'/plan-revisions').json()['current_revision']
    source={'scene_id':plan['scenes'][0]['timeline_id'],'expected_revision':revision,'instruction':'Add moonlight'}
    quote=client.post(path+'/paid-creative-proposal/estimate',json=source)
    assert quote.status_code==200,quote.text
    q=quote.json(); key=str(uuid4());body={**source,'estimate_token':q['estimate_token'],'max_cost':'1','paid_confirmed':True}
    assert client.post(path+'/paid-creative-proposal',json={**body,'paid_confirmed':False},headers={'Idempotency-Key':key}).status_code==403
    result=client.post(path+'/paid-creative-proposal',json=body,headers={'Idempotency-Key':key})
    assert result.status_code==200,result.text
    assert result.json()['proposal']=={'visual_prompt':'Blue moonlight'}
    assert client.get(f'/api/paid-creative-proposals/{key}').json()['status']=='completed'
    assert client.get(f'/api/paid-analyses/{key}').status_code==404
    assert all(item['token']!=key for item in client.get(path+'/paid-analysis').json())
    assert client.post(path+'/paid-creative-proposal',json=body,headers={'Idempotency-Key':key}).status_code==200
    assert len(calls)==1 and client.get(path+'/plan-revisions').json()['current_revision']==revision
    def timeout(payload):
        calls.append(payload)
        raise TimeoutError('synthetic timeout')
    monkeypatch.setattr(creative_edit,'request_openai_creative',timeout)
    next_quote=client.post(path+'/paid-creative-proposal/estimate',json=source).json()
    uncertain_key=str(uuid4()); uncertain_body={**body,'estimate_token':next_quote['estimate_token']}
    assert client.post(path+'/paid-creative-proposal',json=uncertain_body,headers={'Idempotency-Key':uncertain_key}).status_code==502
    assert client.get(f'/api/paid-creative-proposals/{uncertain_key}').json()['status']=='uncertain'
    assert client.post(path+'/paid-creative-proposal',json=uncertain_body,headers={'Idempotency-Key':uncertain_key}).json()['status']=='uncertain'
    assert len(calls)==2
    with Session() as db:
        for token in (key,uncertain_key):
            db.delete(db.get(PaidCreativeProposal,token));db.delete(db.get(PaidDirectorAttempt,token))
        db.commit()


def test_selection_estimate_is_informational_and_keeps_episode_ceiling(client, monkeypatch):
    from backend.api import main
    monkeypatch.setenv('DIRECTOR_PROVIDER','mock')
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    novel=client.post('/api/novels',json={'title':'Selection fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'The gate opens.'}).json()
    path=f"/api/chapters/{chapter['id']}";plan=client.post(path+'/analyze').json()
    segment=plan['scenes'][0]['segments'][0]['id']
    monkeypatch.setattr(main,'paid_voice_quote_for_chapter',lambda *args:({'segments':[{'segment_id':segment,'estimate_micros':120}], 'estimated_micros':120},None))
    estimate=client.get(path+'/estimate',params={'regenerate_speech_segment_ids':segment})
    assert estimate.status_code==200,estimate.text
    assert estimate.json()['selected_regeneration']['speech_estimated_micros']==120
    assert estimate.json()['estimated_paid_total_micros']>=120
    scene_id=plan['scenes'][0]['timeline_id']
    selected=client.get(path+'/estimate',params={'regenerate_image_scene_ids':scene_id,'regenerate_animation_scene_ids':scene_id}).json()['selected_regeneration']
    assert selected['image_scenes']==1 and selected['animation_scenes']==1
    assert selected['animation_estimated_micros'] is None  # No allocation is not a free clip.
    assert client.get(path+'/estimate',params={'regenerate_speech_segment_ids':str(uuid4())}).status_code==400


def test_openai_creative_transport_validates_response_without_network(monkeypatch):
    import httpx
    from backend.services.creative_edit import request_openai_creative
    original=httpx.Client
    requests=[]
    def handler(request):
        requests.append(request)
        return httpx.Response(200,json={'choices':[{'message':{'content':'{"camera":"pan left"}'}}]})
    monkeypatch.setenv('OPENAI_API_KEY','fixture')
    monkeypatch.setattr(httpx,'Client',lambda **kwargs: original(transport=httpx.MockTransport(handler),**kwargs))
    proposal=request_openai_creative({'model':'fixture','messages':[]})
    assert proposal.camera=='pan left' and len(requests)==1
    assert requests[0].url.path=='/v1/chat/completions'


def test_selected_sound_estimate_distinguishes_procedural_from_local(client,monkeypatch):
    from backend.database.db import Session
    from backend.models import Chapter, SoundAsset
    from backend.schemas import Plan, SoundCue
    monkeypatch.setenv('DIRECTOR_PROVIDER','mock')
    novel=client.post('/api/novels',json={'title':'Sound estimate fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Wind blows.'}).json()
    path=f"/api/chapters/{chapter['id']}";client.post(path+'/analyze')
    with Session() as db:
        sound=SoundAsset(novel_id=novel['id'],name='Fixture',path='synthetic-only',source_type='procedural');db.add(sound);db.flush()
        stored=db.get(Chapter,chapter['id']);plan=Plan.model_validate_json(stored.plan);cue=SoundCue(asset_id=sound.id)
        plan.scenes[0].sound_cues=[cue];stored.plan=plan.model_dump_json();db.commit();sound_id=sound.id
    params={'regenerate_sound_cue_ids':str(cue.id)}
    assert client.get(path+'/estimate',params=params).json()['selected_regeneration']['sound_estimated_micros']==0
    with Session() as db:
        db.get(SoundAsset,sound_id).source_type='local_http';db.commit()
    assert client.get(path+'/estimate',params=params).json()['selected_regeneration']['sound_estimated_micros'] is None


def test_anthropic_and_runpod_creative_transports_offline(monkeypatch):
    import httpx
    from backend.services.creative_edit import request_paid_creative
    original=httpx.Client; requests=[]
    def handler(request):
        requests.append(request)
        body=({'content':[{'type':'text','text':'{"camera":"pan right"}'}]} if 'anthropic.com' in request.url.host
              else {'choices':[{'message':{'content':'{"camera":"pan right"}'}}]})
        return httpx.Response(200,json=body)
    monkeypatch.setenv('ANTHROPIC_API_KEY','fixture');monkeypatch.setenv('RUNPOD_API_KEY','fixture')
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handler),**kwargs))
    assert request_paid_creative('anthropic','anthropic-messages-v1',{'model':'fixture'}).camera=='pan right'
    assert request_paid_creative('runpod','endpoint-fixture',{'model':'fixture'}).camera=='pan right'
    assert requests[0].url.host=='api.anthropic.com'
    assert requests[1].url.path=='/v2/endpoint-fixture/openai/v1/chat/completions'


def test_paid_creative_other_directors_use_same_approval_and_no_resubmit(client,monkeypatch):
    from backend.services import creative_edit
    from backend.database.db import Session
    from backend.models import PaidDirectorAttempt, PaidCreativeProposal
    for key,value in {'MONTHLY_BUDGET_USD':'5','NOVELSTUDIO_ENABLE_PAID_GENERATION':'true',
        'ANTHROPIC_API_KEY':'fixture','ANTHROPIC_DIRECTOR_MODEL':'fixture','ANTHROPIC_DIRECTOR_MAX_TOKENS':'512',
        'ANTHROPIC_DIRECTOR_INPUT_USD_PER_MILLION_TOKENS':'1','ANTHROPIC_DIRECTOR_OUTPUT_USD_PER_MILLION_TOKENS':'2',
        'RUNPOD_API_KEY':'fixture','RUNPOD_DIRECTOR_ENDPOINT_ID':'fixture-endpoint','RUNPOD_DIRECTOR_MODEL':'fixture',
        'RUNPOD_DIRECTOR_MAX_TOKENS':'512','RUNPOD_DIRECTOR_INPUT_USD_PER_MILLION_TOKENS':'1',
        'RUNPOD_DIRECTOR_OUTPUT_USD_PER_MILLION_TOKENS':'2','DIRECTOR_PROVIDER':'mock'}.items():monkeypatch.setenv(key,value)
    novel=client.post('/api/novels',json={'title':'Other directors fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A bell rings.'}).json()
    path=f"/api/chapters/{chapter['id']}";plan=client.post(path+'/analyze').json()
    revision=client.get(path+'/plan-revisions').json()['current_revision'];calls=[];tokens=[]
    monkeypatch.setattr(creative_edit,'request_paid_creative',lambda provider,endpoint,payload:(calls.append(provider) or CreativeProposal(camera='pan left')))
    for provider in ('anthropic','runpod'):
        monkeypatch.setenv('DIRECTOR_PROVIDER',provider)
        source={'scene_id':plan['scenes'][0]['timeline_id'],'expected_revision':revision,'instruction':'Change the camera'}
        quote=client.post(path+'/paid-creative-proposal/estimate',json=source)
        assert quote.status_code==200,quote.text
        assert quote.json()['provider']==provider
        token=str(uuid4());tokens.append(token)
        body={**source,'estimate_token':quote.json()['estimate_token'],'max_cost':'1','paid_confirmed':True}
        result=client.post(path+'/paid-creative-proposal',json=body,headers={'Idempotency-Key':token})
        assert result.status_code==200,result.text
        assert client.post(path+'/paid-creative-proposal',json=body,headers={'Idempotency-Key':token}).status_code==200
    assert calls==['anthropic','runpod']
    with Session() as db:
        for token in tokens:
            db.delete(db.get(PaidCreativeProposal,token));db.delete(db.get(PaidDirectorAttempt,token))
        db.commit()
