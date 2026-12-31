from backend.agents.director.director import analyze
from backend.services.costing.video import HailuoVideoSettings, estimate_hailuo


def test_hailuo_allocations_respect_clip_lengths_budget_and_priority(monkeypatch):
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    plan=analyze(1,'First scene.\n\nSecond scene.\n\nThird scene.','fantasy')
    for scene in plan.scenes:
        scene.animation_prompt='A dragon moves';scene.estimated_duration=4
    plan.scenes[1].animation_priority=9;plan.scenes[0].animation_priority=2;plan.scenes[2].animation_priority=1
    settings=HailuoVideoSettings(price_6s_micros=100000,price_10s_micros=200000)
    quote=estimate_hailuo(plan,1,3,'cinematic',12,200000,settings)
    assert quote['estimated_seconds']==12 and quote['estimated_cost_micros']==200000
    assert [item['scene_index'] for item in quote['allocations']]==[0,1]
    assert not quote['generation_available']
    assert str(plan.scenes[2].timeline_id) in quote['skipped_scene_ids']
    changed=estimate_hailuo(plan,1,3,'cinematic',6,200000,settings)
    assert changed['estimated_seconds']==6 and changed['estimate_token']!=quote['estimate_token']


def test_hailuo_allocates_partial_animation_to_long_scenes(monkeypatch):
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    plan=analyze(1,'First scene.\n\nSecond scene.','fantasy')
    plan.scenes[0].estimated_duration=11;plan.scenes[0].animation_prompt='Motion'
    plan.scenes[1].estimated_duration=4;plan.scenes[1].animation_prompt=''
    result=estimate_hailuo(plan,1,1,'full',100,1000000,HailuoVideoSettings(price_6s_micros=100000,price_10s_micros=200000))
    assert len(result['allocations'])==1 and len(result['skipped_scene_ids'])==1
    assert result['allocations'][0]['allocated_seconds']==16 and result['allocations'][0]['clips']==[10,6]
    assert result['allocations'][0]['continuation']=='previous_frame'
    assert not result['allocations'][0]['partial']
    shorter=estimate_hailuo(plan,1,1,'full',6,100000,HailuoVideoSettings(price_6s_micros=100000,price_10s_micros=200000))
    assert shorter['allocations'][0]['allocated_seconds']==6 and shorter['allocations'][0]['partial']


def test_full_allocation_respects_duration_budget_and_clip_limit(monkeypatch):
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    plan=analyze(1,'One scene.','fantasy');scene=plan.scenes[0]
    scene.estimated_duration=300;scene.animation_prompt='Motion'
    settings=HailuoVideoSettings(price_6s_micros=100000,price_10s_micros=200000)
    result=estimate_hailuo(plan,1,1,'full',3600,100000000,settings)
    allocation=result['allocations'][0]
    assert len(allocation['clips'])==20 and allocation['allocated_seconds']==200 and allocation['partial']
    assert result['estimated_cost_micros']==4000000


def test_selected_scene_is_allocated_first_without_changing_priority(monkeypatch):
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    plan=analyze(1,'First scene.\n\nSecond scene.','fantasy')
    for scene in plan.scenes:
        scene.animation_prompt='Motion';scene.estimated_duration=10
    plan.scenes[0].animation_priority=9;plan.scenes[1].animation_priority=0
    settings=HailuoVideoSettings(price_6s_micros=100000,price_10s_micros=200000)
    legacy=estimate_hailuo(plan,1,1,'cinematic',10,200000,settings)
    selected=estimate_hailuo(plan,1,1,'cinematic',10,200000,settings,[plan.scenes[1].timeline_id])
    assert legacy['allocations'][0]['scene_index']==0
    assert selected['allocations'][0]['scene_index']==1
    assert selected['estimated_cost_micros']<=200000 and selected['estimated_seconds']<=10
    assert selected['estimate_token']!=legacy['estimate_token']
    assert plan.scenes[1].animation_priority==0
