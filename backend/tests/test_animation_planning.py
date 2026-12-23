from backend.providers.director import OfflineDirector
from backend.services.animation_planning import AnimationEstimateRequest, estimate


def example_plan():
    plan = OfflineDirector().analyze(1, 'One.\n\nTwo.\n\nThree.', 'fantasy')
    for scene, priority in zip(plan.scenes, [1, 9, 5]):
        scene.animation_priority = priority
        scene.estimated_duration = 4
    return plan


def test_priority_partial_allocation_budget_and_zero():
    plan=example_plan()
    request=AnimationEstimateRequest(mode='cinematic',max_seconds=6,max_cost_micros=500,price_per_second_micros=100,expected_plan_revision=0)
    result=estimate(plan,1,0,request)
    assert [(a['scene_index'],a['allocated_seconds']) for a in result['allocations']] == [(1,4),(2,1)]
    assert result['estimated_seconds'] == 5 and result['estimated_cost_micros'] == 500
    assert result['allocations'][-1]['partial']
    assert result['confirmed_cost_micros'] is None and not result['generation_available']
    request.max_cost_micros=0
    assert estimate(plan,1,0,request)['allocations'] == []
    request.price_per_second_micros=0
    assert estimate(plan,1,0,request)['estimated_seconds'] == 6
    request.mode='economy'
    assert estimate(plan,1,0,request)['allocations'] == []


def test_full_mode_includes_zero_priority_and_tokens_change():
    plan=example_plan();plan.scenes[0].animation_priority=0
    request=AnimationEstimateRequest(mode='full',max_seconds=20,expected_plan_revision=4)
    first=estimate(plan,1,4,request)
    assert len(first['allocations']) == 3
    plan.scenes[0].visual_prompt='Changed'
    assert first['estimate_token'] != estimate(plan,1,4,request)['estimate_token']
    request.max_seconds=3
    assert first['estimate_token'] != estimate(plan,1,4,request)['estimate_token']


def test_api_estimates_are_nonexecuting_and_gates_modes(client):
    novel=client.post('/api/novels',json={'title':'Animation plan'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon awoke.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    base=f"/api/chapters/{chapter['id']}"
    data={'mode':'cinematic','max_seconds':5,'max_cost_micros':500,'price_per_second_micros':100,'expected_plan_revision':1}
    result=client.post(base+'/animation-estimate',json=data)
    assert result.status_code==200 and not result.json()['generation_available']
    data['expected_plan_revision']=0
    assert client.post(base+'/animation-estimate',json=data).status_code==409
    assert client.post(base+'/jobs',json={'animation_mode':'cinematic'}).status_code==403
    assert client.post(base+'/jobs',json={'animation_mode':'full'}).status_code==403
    assert client.post(base+'/jobs',json={'lip_sync':True}).status_code==400
    capabilities=client.get('/api/video/capabilities').json()
    assert capabilities['economy']['available'] and not capabilities['cinematic']['available'] and not capabilities['lip_sync']['available']
