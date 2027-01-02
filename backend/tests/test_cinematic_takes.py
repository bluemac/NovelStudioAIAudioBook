from uuid import uuid4
import pytest
from pydantic import ValidationError
from backend.schemas import AnimationTake, Scene, Segment
from backend.jobs.worker import motion_prompt_for_time


def test_optional_takes_keep_legacy_serialization_and_select_progressive_directions():
    scene=Scene(id='scene',chapter_id=1,description='A creature prepares.',visual_prompt='A creature',
        animation_prompt='Original motion',segments=[Segment(kind='narration',speaker='Narrator',text='It prepares.')])
    assert 'animation_takes' not in scene.model_dump(mode='json')
    assert motion_prompt_for_time(scene,0)=='Original motion'
    scene.animation_takes=[AnimationTake(start=0,end=10,motion_prompt='Prepare.'),
                           AnimationTake(start=10,end=16,motion_prompt='Continue the action.')]
    scene=Scene.model_validate(scene.model_dump())
    assert motion_prompt_for_time(scene,0)=='Prepare.'
    assert motion_prompt_for_time(scene,10)=='Continue the action.'
    with pytest.raises(ValidationError):
        Scene.model_validate({**scene.model_dump(), 'animation_takes':[{'start':0,'end':10,'motion_prompt':'Move','anchor_segment_id':str(uuid4())}]})


def test_live_action_preset_expands_while_custom_style_is_preserved():
    from backend.agents.director.director import analyze
    from backend.services.visual_style import LIVE_ACTION_FANTASY, visual_style_direction
    scene=analyze(1,'The lantern glows. ',LIVE_ACTION_FANTASY).scenes[0]
    assert 'photorealistic live-action cinematography' in scene.visual_prompt
    assert visual_style_direction('custom ink style')=='custom ink style'


def test_source_grounded_beats_follow_measured_speech_without_changing_text():
    from backend.providers.director import MotionBeat
    from backend.services.cinematic_planning import apply_motion_beats
    text='The beast tenses. Its jaws open slowly. Then it roars.'
    segment=Segment(kind='narration',speaker='Narrator',text=text)
    scene=Scene(id='scene',chapter_id=1,description='A beast faces a rival.',visual_prompt='A beast',
        animation_prompt='A beast faces a rival.',estimated_duration=16,segments=[segment])
    beats=[MotionBeat(segment_index=0,excerpt='jaws open',motion_prompt='The beast slowly opens its jaw.'),
           MotionBeat(segment_index=0,excerpt='it roars',motion_prompt='The beast roars and settles.')]
    apply_motion_beats(scene,beats)
    assert scene.segments[0].text==text
    assert len(scene.animation_takes)==3
    assert 'roar' not in motion_prompt_for_time(scene,0).lower()
    assert 'opens' in motion_prompt_for_time(scene,10,[(0,16,text)])
    assert 'roars' in motion_prompt_for_time(scene,15,[(0,16,text)])
    assert scene.animation_takes[1].anchor_segment_id==segment.id
    assert 'estimated' in scene.animation_takes[1].continuity


def test_quiet_scene_does_not_invent_motion_beats():
    from backend.services.cinematic_planning import apply_motion_beats
    scene=Scene(id='quiet',chapter_id=1,description='Two friends talk.',visual_prompt='Two friends',
        animation_prompt='A steady camera.',segments=[Segment(kind='dialogue',speaker='Mira',text='Hello.')])
    apply_motion_beats(scene,[])
    assert not scene.animation_takes
    assert motion_prompt_for_time(scene,0)=='A steady camera.'


def test_hailuo_quality_is_bound_without_changing_legacy_settings(monkeypatch):
    from backend.services.costing.video import configured_hailuo_video
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    monkeypatch.setenv('RUNPOD_VIDEO_6S_MAX_COST_USD','0.2')
    monkeypatch.setenv('RUNPOD_VIDEO_10S_MAX_COST_USD','0.4')
    monkeypatch.delenv('RUNPOD_VIDEO_GO_FAST',raising=False)
    fast=configured_hailuo_video()
    assert fast.go_fast and 'go_fast' not in fast.model_dump()
    monkeypatch.setenv('RUNPOD_VIDEO_GO_FAST','false')
    quality=configured_hailuo_video()
    assert quality.go_fast is False and quality.model_dump()['go_fast'] is False
    assert quality.model_dump()!=fast.model_dump()
    assert configured_hailuo_video({'runpod_video_quality':'fast'}).go_fast is True
    assert configured_hailuo_video({'runpod_video_quality':'quality'}).go_fast is False


def test_takes_include_only_actions_in_current_clip_and_respect_delayed_speech():
    segment=Segment(kind='narration',speaker='Narrator',text='A creature prepares and roars.')
    scene=Scene(id='timed',chapter_id=1,description='A creature.',visual_prompt='A creature',
        animation_prompt='Do not use future action.',segments=[segment],animation_takes=[
            AnimationTake(start=0,end=10,motion_prompt='Prepare.',anchor_segment_id=segment.id,anchor_fraction=0),
            AnimationTake(start=10,end=16,motion_prompt='Roar.',anchor_segment_id=segment.id,anchor_fraction=.8)])
    measured=[(3,18,segment.text)]
    first=motion_prompt_for_time(scene,0,measured,10)
    assert 'until the narrated action' in first and 'Prepare.' in first and 'Roar.' not in first
    assert 'Roar.' in motion_prompt_for_time(scene,10,measured,6)


def test_existing_chapter_suggests_draft_without_changing_saved_plan(client):
    from backend.schemas import Plan
    novel=client.post('/api/novels',json={'title':'Cinematic fixture'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'The creature opens its jaw. Then it roars.'}).json()
    scene=Scene(id='one',chapter_id=chapter['id'],description='A creature.',visual_prompt='A creature',animation_prompt='A manual direction',segments=[Segment(kind='narration',speaker='Narrator',text='The creature opens its jaw. Then it roars.')])
    path=f"/api/chapters/{chapter['id']}"
    assert client.put(path+'/plan',json=Plan(scenes=[scene]).model_dump(mode='json')).status_code==200
    before=client.get(path+'/plan-revisions').json()
    result=client.post(path+'/cinematic-direction-draft',json={'scene':scene.model_dump(mode='json')})
    assert result.status_code==200, result.text
    assert len(result.json()['animation_takes'])==2
    assert client.get(path+'/plan-revisions').json()==before
    scene.animation_takes=[AnimationTake(start=0,end=3,motion_prompt='Manual take')]
    assert client.post(path+'/cinematic-direction-draft',json={'scene':scene.model_dump(mode='json')}).status_code==409


def test_continuation_frame_rejects_extreme_black_and_white(tmp_path):
    from PIL import Image
    from backend.jobs.worker import continuation_frame_is_usable
    path=tmp_path/'frame.png'
    for color in ['black','white','gray']:
        Image.new('RGB',(32,32),color).save(path)
        assert not continuation_frame_is_usable(path)
    image=Image.new('RGB',(32,32),'gray')
    for x in range(16):
        for y in range(32): image.putpixel((x,y),(60,100,140))
    image.save(path)
    assert continuation_frame_is_usable(path)


def test_progressive_sixteen_second_direction_does_not_reveal_late_action_early():
    from backend.providers.director import MotionBeat
    from backend.services.cinematic_planning import apply_motion_beats
    from backend.services.visual_style import LIVE_ACTION_FANTASY, visual_style_direction
    segments=[Segment(kind='narration',speaker='Narrator',text='The creature crouches on the rocky ridge.'),
              Segment(kind='narration',speaker='Narrator',text='It lifts its head and opens its jaw.'),
              Segment(kind='narration',speaker='Narrator',text='It roars, scattering gravel as its rival braces.')]
    scene=Scene(id='action',chapter_id=1,description='A creature faces a rival on a ridge.',
        visual_prompt=visual_style_direction(LIVE_ACTION_FANTASY)+'; a creature crouches opposite an armored rival, both jaws closed',
        animation_prompt='Maintain the established composition.',estimated_duration=16,segments=segments)
    apply_motion_beats(scene,[MotionBeat(segment_index=0,excerpt=segments[0].text,motion_prompt='The creature crouches; the camera tracks low.'),
        MotionBeat(segment_index=1,excerpt=segments[1].text,motion_prompt='The creature lifts its head and opens its jaw.'),
        MotionBeat(segment_index=2,excerpt=segments[2].text,motion_prompt='The creature roars; gravel scatters, the rival braces, then movement settles.')])
    measured=[(0,8,segments[0].text),(8,13,segments[1].text),(13,16,segments[2].text)]
    first=motion_prompt_for_time(scene,0,measured,10)
    second=motion_prompt_for_time(scene,10,measured,6)
    assert 'roars' not in first and 'opens its jaw' in first
    assert 'opens its jaw' in second and 'rival braces' in second and 'movement settles' in second
    assert 'do not restart' in second
    assert 'both jaws closed' in scene.visual_prompt and len(scene.animation_takes)==3


def test_limited_animation_allocation_reports_partial_and_binds_directions(monkeypatch):
    from backend.schemas import Plan
    from backend.services.costing.video import HailuoVideoSettings, estimate_hailuo
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    scene=Scene(id='action',chapter_id=1,description='A creature prepares.',visual_prompt='A creature',
        animation_prompt='Prepare.',estimated_duration=16,animation_priority=7,
        segments=[Segment(kind='narration',speaker='Narrator',text='The creature prepares.')],
        animation_takes=[AnimationTake(start=0,end=16,motion_prompt='Prepare.')])
    settings=HailuoVideoSettings(price_6s_micros=100000,price_10s_micros=200000)
    before=estimate_hailuo(Plan(scenes=[scene]),1,1,'full',10,200000,settings)
    assert before['allocations'][0]['clips']==[10] and before['allocations'][0]['partial']
    scene.animation_takes[0].motion_prompt='Turn slowly.'
    after=estimate_hailuo(Plan(scenes=[scene]),1,1,'full',10,200000,settings)
    assert before['estimate_token']!=after['estimate_token']
    assert scene.segments[0].text=='The creature prepares.'
    complete=estimate_hailuo(Plan(scenes=[scene]),1,1,'full',16,300000,settings)
    assert complete['allocations'][0]['clips']==[10,6] and not complete['allocations'][0]['partial']


def test_sound_action_anchor_uses_measured_speech_and_preserves_legacy():
    from backend.schemas import SoundCue
    from backend.jobs.worker import sound_cue_offset
    from backend.services.timeline.document import document_from_plan, apply_document, TimelineDocument
    from backend.schemas import Plan
    segment=Segment(kind='narration',speaker='Narrator',text='A rumble becomes thunder.')
    cue=SoundCue(asset_id=1,anchor_segment_id=segment.id,anchor_fraction=.75)
    assert sound_cue_offset(cue,[segment],[(2,10,segment.text)]) == 8
    assert 'anchor_fraction' not in SoundCue(asset_id=1).model_dump()
    scene=Scene(id='sound',chapter_id=1,description='A storm.',visual_prompt='Storm clouds',segments=[segment],sound_cues=[cue])
    plan=Plan(scenes=[scene]);data=document_from_plan(plan,1).model_dump(mode='json')
    data['sound'][0].pop('anchor_fraction')
    assert apply_document(plan,TimelineDocument.model_validate(data)).scenes[0].sound_cues[0].anchor_fraction==.75


def test_local_suggestions_split_action_clauses_without_revealing_later_action():
    from backend.services.cinematic_planning import apply_motion_beats, suggest_source_beats
    text='The creature opens its jaw and roars.'
    scene=Scene(id='clauses',chapter_id=1,description='A creature.',visual_prompt='A creature',
        animation_prompt='A creature waits.',estimated_duration=16,
        segments=[Segment(kind='narration',speaker='Narrator',text=text)])
    apply_motion_beats(scene,suggest_source_beats(scene))
    assert len(scene.animation_takes)==2
    assert 'roars' not in scene.animation_takes[0].motion_prompt
    assert 'roars' in scene.animation_takes[1].motion_prompt
    assert scene.segments[0].text==text


def test_svd_coverage_does_not_count_looped_frames_as_new_motion():
    from backend.jobs.worker import unique_motion_seconds
    assert unique_motion_seconds('comfyui_svd',16)==pytest.approx(25/6)
    assert unique_motion_seconds('runpod_hailuo',10,9.9)==9.9


def test_cinematic_fit_fills_frame_without_stretching_and_preserves_legacy():
    from backend.jobs.worker import animation_fit_filter
    assert 'force_original_aspect_ratio=increase,crop=1920:1080' in animation_fit_filter(1920,1080,True)
    assert 'force_original_aspect_ratio=decrease,pad=1920:1080' in animation_fit_filter(1920,1080,False)


def test_offline_cinematic_opening_omits_later_action():
    from backend.agents.director.director import analyze
    from backend.services.visual_style import LIVE_ACTION_FANTASY
    plan=analyze(1,'A watchful creature opens its jaw and roars.',LIVE_ACTION_FANTASY)
    scene=plan.scenes[0]
    assert 'opening composition' in scene.visual_prompt
    assert 'roars' not in scene.visual_prompt and 'opens' not in scene.visual_prompt
    assert 'roars' in scene.segments[0].text


def test_source_sound_events_are_anchored_without_inventing_action():
    from backend.services.cinematic_planning import source_sound_events
    narration=Segment(kind='narration',speaker='Narrator',text='The creature roared and scattering gravel followed.')
    dialogue=Segment(kind='dialogue',speaker='Mira',text='I remember the rain.')
    scene=Scene(id='events',chapter_id=1,description='A creature.',visual_prompt='A creature',segments=[narration,dialogue])
    events=source_sound_events(scene)
    assert [event[0] for event in events]==['roar','debris']
    assert all(event[1]==narration.id and 0 <= event[2] <= 1 for event in events)


def test_automatic_two_clip_directions_keep_late_release_out_of_first_clip():
    from backend.services.cinematic_planning import apply_motion_beats, suggest_source_beats
    segments=[Segment(kind='narration',speaker='Narrator',text='The blue-maned creature crouches opposite its armored rival.'),
              Segment(kind='narration',speaker='Narrator',text='The creature opens its jaw.'),
              Segment(kind='narration',speaker='Narrator',text='It roars and the armored creature braces as gravel scatters.')]
    scene=Scene(id='action',chapter_id=1,description='Two creatures face each other on a rocky ridge.',
                visual_prompt='Two creatures face each other with jaws closed.',animation_prompt='The creatures wait.',
                estimated_duration=16,segments=segments)
    apply_motion_beats(scene,suggest_source_beats(scene))
    measured=[(0,8,segments[0].text),(8,13,segments[1].text),(13,16,segments[2].text)]
    first=motion_prompt_for_time(scene,0,measured,10)
    second=motion_prompt_for_time(scene,10,measured,6)
    assert 'opens' in first and 'roars' not in first
    assert 'roars' in second and 'braces' in second and 'gravel scatters' in second
    assert [segment.text for segment in scene.segments]==[item[2] for item in measured]


def test_replanning_preserves_manual_media_speech_and_character_selection():
    from backend.services.cinematic_planning import apply_motion_beats, suggest_source_beats
    segment=Segment(kind='dialogue',speaker='Lina',text='Wait for me.')
    narration=Segment(kind='narration',speaker='Narrator',text='Lina turns toward the doorway.')
    scene=Scene(id='manual',chapter_id=1,description='Lina at a door.',visual_prompt='A manually composed portrait',
        image_asset_id=12,reference_item_id=8,animation_prompt='A manually written movement',characters=['Lina'],segments=[segment,narration])
    before=scene.model_dump(mode='json')
    apply_motion_beats(scene,suggest_source_beats(scene))
    after=scene.model_dump(mode='json');after.pop('animation_takes')
    assert after==before


def test_local_direction_keeps_described_transformation_and_release_in_order():
    from backend.services.cinematic_planning import apply_motion_beats, suggest_source_beats
    text='Iris fused with her hawk. She opened her beak and emitted a cry. The wave impacted the stone guardian.'
    scene=Scene(id='fusion',chapter_id=1,description='Iris faces a guardian.',visual_prompt='Iris beside a stone guardian',
        animation_prompt='Hold.',estimated_duration=16,segments=[Segment(kind='narration',speaker='Narrator',text=text)])
    apply_motion_beats(scene,suggest_source_beats(scene))
    combined=' '.join(take.motion_prompt for take in scene.animation_takes)
    assert 'fused' in combined and 'opened' in combined and 'emitted' in combined and 'impacted' in combined
    assert scene.segments[0].text==text


def test_fallback_opening_retains_spatial_context_without_later_action():
    from backend.services.cinematic_planning import opening_setup
    result=opening_setup('The blue-maned creature crouches opposite an armored rival on a rocky ridge. It roars.')
    assert 'blue-maned creature' in result and 'armored rival on a rocky ridge' in result
    assert 'crouches' not in result and 'roars' not in result


def test_splitting_long_speech_remaps_motion_anchor_to_correct_chunk():
    from backend.providers.director import split_model_speech
    from backend.schemas import Plan
    text=('first ' * 800)+' then the creature roars.'
    segment=Segment(kind='narration',speaker='Narrator',text=text)
    fraction=text.index('roars')/len(text)
    take=AnimationTake(start=0,end=20,motion_prompt='The creature roars.',anchor_segment_id=segment.id,anchor_fraction=fraction)
    scene=Scene(id='long',chapter_id=1,description='A creature.',visual_prompt='A creature',segments=[segment],animation_takes=[take])
    result=split_model_speech(Plan(scenes=[scene])).scenes[0]
    assert ''.join(item.text for item in result.segments)==text and len(result.segments)>1
    anchored=next(item for item in result.segments if item.id==result.animation_takes[0].anchor_segment_id)
    assert 'roars' in anchored.text and anchored.id!=segment.id


def test_cinematic_action_fixture_creates_opening_and_budgeted_progressive_clips(monkeypatch):
    from backend.agents.director.director import analyze
    from backend.services.visual_style import LIVE_ACTION_FANTASY
    from backend.services.cinematic_planning import apply_motion_beats, suggest_source_beats
    from backend.services.costing.video import HailuoVideoSettings, estimate_hailuo
    from backend.schemas import Plan
    monkeypatch.setenv('MONTHLY_BUDGET_USD','5')
    lines=['The blue-maned creature crouches opposite an armored horned creature on a rocky ledge.',
           'The creature opens its jaw.',
           'It roars and the armored creature braces as gravel scatters.']
    scene=analyze(1,' '.join(lines),LIVE_ACTION_FANTASY).scenes[0]
    assert 'blue-maned creature' in scene.visual_prompt and 'armored horned creature' in scene.visual_prompt
    assert 'roars' not in scene.visual_prompt
    scene.segments=[Segment(kind='narration',speaker='Narrator',text=line) for line in lines]
    scene.estimated_duration=16;scene.animation_priority=9;scene.animation_prompt='Maintain the established composition.'
    apply_motion_beats(scene,suggest_source_beats(scene))
    settings=HailuoVideoSettings(price_6s_micros=100000,price_10s_micros=200000,go_fast=False)
    estimate=estimate_hailuo(Plan(scenes=[scene]),1,1,'full',16,300000,settings)
    assert estimate['allocations'][0]['clips']==[10,6]
    assert estimate['video_quality']=='quality' and estimate['allocations'][0]['direction_takes']
    measured=[(0,8,lines[0]),(8,13,lines[1]),(13,16,lines[2])]
    buildup=motion_prompt_for_time(scene,0,measured,10)
    release=motion_prompt_for_time(scene,10,measured,6)
    assert 'roars' not in buildup and 'opens' in buildup
    assert 'roars' in release and 'braces' in release and 'gravel scatters' in release
