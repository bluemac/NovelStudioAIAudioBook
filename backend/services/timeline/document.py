"""Versioned timeline documents backed by immutable scene-plan revisions.

Times are seconds relative to each scene. Speech length is not estimated here;
measured speech overlap and truncation are checked by the worker when rendered.
Music items edit scene mood, while the uploaded music source remains episode-wide.
"""
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ...schemas import Plan, Segment, SoundCue


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class TimelineScene(StrictModel):
    id: UUID
    target_duration: float | None = Field(default=None, ge=0.1, le=3600, allow_inf_nan=False)
    transition: Literal['cut', 'fade'] = 'cut'
    visual_crossfade_to_next: float = Field(default=0, ge=0, le=2, allow_inf_nan=False)
    overlap_to_next: float = Field(default=0, ge=0, le=2, allow_inf_nan=False)
    sound_gain: float = Field(default=1, ge=0, le=2, allow_inf_nan=False)
    estimated_duration: float = Field(default=0, allow_inf_nan=False, description='Director estimate in seconds; not measured audio')


class VisualItem(StrictModel):
    scene_id: UUID
    kind: Literal['visual'] = 'visual'
    visual_prompt: str
    image_asset_id: int | None = Field(default=None, gt=0)
    reference_item_id: int | None = Field(default=None, gt=0)
    camera: str


class SpeechItem(Segment):
    model_config = ConfigDict(extra='forbid')
    scene_id: UUID
    order: int = Field(ge=0, le=9999)


class SoundItem(SoundCue):
    model_config = ConfigDict(extra='forbid')
    scene_id: UUID
    order: int = Field(ge=0, le=9999)


class MusicItem(StrictModel):
    scene_id: UUID
    kind: Literal['music_mood'] = 'music_mood'
    mood: str


class EpisodeMusic(StrictModel):
    id: Literal['episode:music'] = 'episode:music'
    kind: Literal['music'] = 'music'
    source: Literal['novel', 'placeholder', 'silence']


class TimelineDocument(StrictModel):
    schema_version: Literal[2]
    revision: int | None = Field(ge=0)
    unit: Literal['seconds'] = 'seconds'
    timing: Literal['scene-relative'] = 'scene-relative'
    scenes: list[TimelineScene] = Field(min_length=1, max_length=100)
    visual: list[VisualItem] = Field(max_length=100)
    speech: list[SpeechItem]
    sound: list[SoundItem] = Field(max_length=800)
    music: list[MusicItem] = Field(max_length=100)
    episode_music: EpisodeMusic

    @model_validator(mode='after')
    def validate_layout(self):
        scene_ids = [scene.id for scene in self.scenes]
        if len(set(scene_ids)) != len(scene_ids): raise ValueError('Scene IDs must be unique')
        for name, items in [('visual', self.visual), ('music', self.music)]:
            ids = [item.scene_id for item in items]
            if len(ids) != len(scene_ids) or set(ids) != set(scene_ids):
                raise ValueError(f'Exactly one {name} item is required per scene')
        item_ids = scene_ids + [item.id for item in self.speech] + [item.id for item in self.sound]
        if len(item_ids) != len(set(item_ids)): raise ValueError('Timeline item IDs must be unique')
        for scene_id in scene_ids:
            for name, items in [('speech',self.speech),('sound',self.sound)]:
                ordered = [item.order for item in items if item.scene_id == scene_id]
                if sorted(ordered) != list(range(len(ordered))):
                    raise ValueError(f'{name.title()} order must be consecutive within a scene')
                if name == 'speech' and not ordered: raise ValueError('Each scene requires at least one speech item')
                if name == 'sound' and len(ordered) > 8: raise ValueError('A scene may have at most 8 sound cues')
        if any(item.scene_id not in scene_ids for item in [*self.speech,*self.sound]):
            raise ValueError('Track item refers to an unknown scene')
        return self


def document_from_plan(plan: Plan, revision: int | None) -> TimelineDocument:
    scenes=[]; visual=[]; speech=[]; sound=[]; music=[]
    for scene in plan.scenes:
        scene_id=scene.timeline_id
        scenes.append(TimelineScene(id=scene_id, target_duration=scene.target_duration, transition=scene.transition, visual_crossfade_to_next=scene.visual_crossfade_to_next, overlap_to_next=scene.overlap_to_next, sound_gain=scene.sound_gain, estimated_duration=scene.estimated_duration))
        visual.append(VisualItem(scene_id=scene_id, visual_prompt=scene.visual_prompt, image_asset_id=scene.image_asset_id, reference_item_id=scene.reference_item_id, camera=scene.camera))
        speech.extend(SpeechItem(**item.model_dump(), scene_id=scene_id, order=order) for order,item in enumerate(scene.segments))
        sound.extend(SoundItem(**item.model_dump(), scene_id=scene_id, order=order) for order,item in enumerate(scene.sound_cues))
        music.append(MusicItem(scene_id=scene_id, mood=scene.music_mood))
    return TimelineDocument(schema_version=2, revision=revision, scenes=scenes, visual=visual, speech=speech, sound=sound, music=music, episode_music=EpisodeMusic(source=plan.music_source))


def apply_document(plan: Plan, document: TimelineDocument) -> Plan:
    """Translate a document to the existing rendering format without data loss."""
    originals = {scene.timeline_id:scene for scene in plan.scenes}
    if set(originals) != {scene.id for scene in document.scenes}:
        raise ValueError('Timeline scenes must match the saved plan; reload before editing')
    visuals = {item.scene_id:item for item in document.visual}
    moods = {item.scene_id:item for item in document.music}
    original_speech = {item.id:item for scene in plan.scenes for item in scene.segments}
    original_sound = {item.id:item for scene in plan.scenes for item in scene.sound_cues}
    def speech_data(item):
        data=item.model_dump(mode='json', exclude={'scene_id','order'})
        prior=original_speech.get(item.id)
        if prior:
            # Older clients may not know these review fields. Omission must
            # not silently confirm a segment, even when it moves to a new scene.
            for field in ('speaker_needs_review','director_needs_review'):
                if field not in item.model_fields_set: data[field]=getattr(prior,field)
        return data
    scenes = []
    for entry in document.scenes:
        source = originals[entry.id].model_dump(mode='json')
        visual = visuals[entry.id]
        if entry.estimated_duration < 0 and entry.estimated_duration != originals[entry.id].estimated_duration:
            raise ValueError('Estimated duration cannot be negative')
        source.update(target_duration=entry.target_duration, estimated_duration=entry.estimated_duration, transition=entry.transition, visual_crossfade_to_next=entry.visual_crossfade_to_next,
                      visual_prompt=visual.visual_prompt, image_asset_id=visual.image_asset_id, reference_item_id=visual.reference_item_id,
                      camera=visual.camera, music_mood=moods[entry.id].mood)
        if 'overlap_to_next' in entry.model_fields_set: source['overlap_to_next'] = entry.overlap_to_next
        if 'sound_gain' in entry.model_fields_set: source['sound_gain'] = entry.sound_gain
        source['segments'] = [speech_data(item) for item in sorted(document.speech,key=lambda item:item.order) if item.scene_id == entry.id]
        source['sound_cues'] = []
        for item in sorted(document.sound,key=lambda item:item.order):
            if item.scene_id != entry.id: continue
            data=item.model_dump(mode='json', exclude={'scene_id','order'})
            prior=original_sound.get(item.id)
            if prior and 'anchor_fraction' not in item.model_fields_set and item.anchor_segment_id == prior.anchor_segment_id:
                if prior.anchor_fraction is not None: data['anchor_fraction']=prior.anchor_fraction
            source['sound_cues'].append(data)
        if entry.target_duration is not None:
            if any(item.get('start_offset') is not None and item['start_offset'] >= entry.target_duration for item in source['segments']):
                raise ValueError('Speech cannot start at or after the scene target duration')
            if any(item['offset'] >= entry.target_duration for item in source['sound_cues']):
                raise ValueError('Sound cue cannot start at or after the scene target duration')
        scenes.append(source)
    return Plan.model_validate({'scenes':scenes, 'music_source':document.episode_music.source, 'production_mode':plan.production_mode})
