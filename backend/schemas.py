from typing import Literal
from decimal import Decimal
from uuid import UUID, uuid4, uuid5
from copy import deepcopy
from pydantic import BaseModel, Field, field_validator, model_validator

class NovelCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    style: str = Field(default='cinematic anime fantasy', min_length=1, max_length=100)

    @field_validator('title')
    @classmethod
    def clean_title(cls, value: str) -> str:
        value = value.strip()
        if not value: raise ValueError('Novel title cannot be blank')
        return value

    @field_validator('style')
    @classmethod
    def clean_style(cls, value: str) -> str:
        value = value.strip()
        if not value: raise ValueError('Visual style cannot be blank')
        return value

class NovelStyleUpdate(BaseModel):
    style: str = Field(min_length=1, max_length=100)

    @field_validator('style')
    @classmethod
    def clean_style(cls, value: str) -> str:
        value = value.strip()
        if not value: raise ValueError('Visual style cannot be blank')
        return value
class ChapterCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    number: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=200000)

    @field_validator('title', 'text')
    @classmethod
    def require_content(cls, value: str) -> str:
        if not value.strip(): raise ValueError('Chapter title and text cannot be blank')
        return value
class Segment(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    kind: Literal['narration', 'dialogue', 'thought']
    speaker: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=200000)
    emotion: str = Field(default='neutral', max_length=100)
    volume: float = Field(default=1.0, ge=0, le=2, allow_inf_nan=False)
    pause_after: float = Field(default=0.25, ge=0, le=5, allow_inf_nan=False, description='Seconds of silence before the next segment in this scene')
    start_offset: float | None = Field(default=None, ge=0, le=3600, allow_inf_nan=False, description='Optional start in seconds relative to the scene; overlaps with measured earlier speech are rejected')

    @field_validator('text')
    @classmethod
    def require_spoken_text(cls, value: str) -> str:
        if not value.strip(): raise ValueError('Spoken text cannot be blank')
        return value

    @field_validator('speaker')
    @classmethod
    def clean_speaker(cls, value: str) -> str:
        value = value.strip()
        if not value: raise ValueError('Speaker must not be blank')
        return value
class SoundCue(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    asset_id: int = Field(gt=0)
    offset: float = Field(default=0, ge=0, le=3600, allow_inf_nan=False)
    volume: float = Field(default=0.4, ge=0, le=1, allow_inf_nan=False)
    fade_in: float = Field(default=0, ge=0, le=30, allow_inf_nan=False)
    fade_out: float = Field(default=0, ge=0, le=30, allow_inf_nan=False)
class Scene(BaseModel):
    timeline_id: UUID = Field(default_factory=uuid4)
    id: str
    chapter_id: int
    description: str
    location: str = 'unknown'
    characters: list[str] = []
    segments: list[Segment] = Field(min_length=1)
    visual_prompt: str
    image_asset_id: int | None = Field(default=None, gt=0)
    animation_prompt: str = ''
    camera: str = 'slow zoom'
    transition: Literal['cut', 'fade'] = 'cut'
    visual_crossfade_to_next: float = Field(default=0, ge=0, le=2, allow_inf_nan=False, description='Visual-only blend into the next scene in seconds; speech timing is unchanged')
    sound_effects: list[str] = []
    sound_cues: list[SoundCue] = Field(default_factory=list, max_length=8)
    visual_effects: list[Literal['particles']] = Field(default_factory=list)
    music_mood: str = 'atmospheric'
    estimated_duration: float = 0
    target_duration: float | None = Field(default=None, ge=0.1, le=3600, allow_inf_nan=False, description='Minimum scene duration in seconds; must not truncate measured speech')
    animation_priority: int = Field(default=0, ge=0, le=10)
    continuity: str = ''

    @field_validator('visual_crossfade_to_next')
    @classmethod
    def crossfade_has_visible_duration(cls, value):
        if 0 < value < 0.1:
            raise ValueError('A visual crossfade must be at least 0.1 seconds')
        return value

class Plan(BaseModel):
    scenes: list[Scene] = Field(min_length=1, max_length=100)

    @model_validator(mode='before')
    @classmethod
    def assign_legacy_item_ids(cls, value):
        # Legacy snapshots had no item IDs. The same snapshot always gets the
        # same IDs, without mutating historical records or consuming randomness.
        if not isinstance(value, dict) or not isinstance(value.get('scenes'), list): return value
        result = deepcopy(value)
        namespace = UUID('64bf2a93-97b6-44d0-9129-dbe8a3e050c3')
        for scene_index, scene in enumerate(result['scenes']):
            if not isinstance(scene, dict): continue
            scope = f"{scene.get('chapter_id')}:{scene.get('id')}:{scene_index}"
            if 'timeline_id' not in scene: scene['timeline_id'] = str(uuid5(namespace, f'{scope}:scene'))
            for kind in ('segments', 'sound_cues'):
                items = scene.get(kind, [])
                if not isinstance(items, list): continue
                for index, item in enumerate(items):
                    if isinstance(item, dict) and 'id' not in item:
                        item['id'] = str(uuid5(namespace, f'{scope}:{kind}:{index}'))
        return result

    @model_validator(mode='after')
    def unique_item_ids(self):
        ids = [scene.timeline_id for scene in self.scenes] + [item.id for scene in self.scenes for item in [*scene.segments, *scene.sound_cues]]
        if len(ids) != len(set(ids)): raise ValueError('Timeline item IDs must be unique within the plan')
        return self
class PlanRevisionWrite(BaseModel):
    expected_revision: int = Field(ge=0)
    plan: Plan

class SyntheticSoundCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: Literal['wind', 'rain', 'magic']
    duration: float = Field(default=3, ge=.5, le=10, allow_inf_nan=False)
    seed: int = Field(default=0, ge=0, le=2147483647)

    @field_validator('name')
    @classmethod
    def clean_name(cls, value):
        value = value.strip()
        if not value: raise ValueError('Sound name cannot be blank')
        return value

class CharacterUpdate(BaseModel):
    description: str = ''
    voice_id: str = Field(min_length=1, max_length=100)
    speaking_rate: float | None = Field(default=None, ge=0.65, le=1.5, allow_inf_nan=False)
class CharacterProfileWrite(BaseModel):
    appearance: str = Field(default='', max_length=2000)
    apparent_age: str = Field(default='', max_length=200)
    personality: str = Field(default='', max_length=2000)
    hair: str = Field(default='', max_length=500)
    eyes: str = Field(default='', max_length=500)
    clothing: str = Field(default='', max_length=2000)
    abilities: str = Field(default='', max_length=2000)
    voice_description: str = Field(default='', max_length=1000)

class CharacterAliasWrite(BaseModel):
    name: str = Field(min_length=1, max_length=200)

    @field_validator('name')
    @classmethod
    def clean_name(cls, value):
        value = ' '.join(value.split())
        if not value: raise ValueError('Alias cannot be blank')
        return value

class ReferenceItemWrite(BaseModel):
    image_asset_id: int = Field(gt=0)
    label: str = Field(default='', max_length=200)
    angle: str = Field(default='', max_length=100)
    expression: str = Field(default='', max_length=100)
    pose: str = Field(default='', max_length=100)
    approved: bool = False
    start_chapter: int | None = Field(default=None, ge=1)
    end_chapter: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def valid_range(self):
        if self.end_chapter is not None and (self.start_chapter is None or self.end_chapter < self.start_chapter):
            raise ValueError('Choose a start chapter no later than the end chapter')
        return self

class CharacterReferenceUpdate(BaseModel):
    image_asset_id: int | None = Field(ge=1)

class SpeechSelection(BaseModel):
    scene: int = Field(ge=0)
    segment: int = Field(ge=0)

class JobCreate(BaseModel):
    expected_plan_revision: int | None = Field(default=None, ge=0)
    max_cost: Decimal = Field(default=Decimal('0'), ge=0, le=1000000, max_digits=13, decimal_places=6)
    approved_estimate_token: str | None = None
    max_images: int = Field(default=100, ge=0, le=1000)
    resolution: Literal['preview', '720p', '1080p', '4k'] = '720p'
    render_quality: Literal['fast', 'balanced', 'high'] = 'fast'
    embed_subtitles: bool = False
    normalize_audio: bool = False
    aspect_ratio: Literal['16:9', '9:16'] = '16:9'
    music_volume: float = Field(default=0.15, ge=0, le=1, allow_inf_nan=False)
    ducking_ratio: float = Field(default=8, ge=1, le=20, allow_inf_nan=False)
    narrator_volume: float = Field(default=1.0, ge=0, le=2, allow_inf_nan=False)
    regenerate_images: list[int] = Field(default_factory=list, max_length=100)
    regenerate_image_scene_ids: list[UUID] = Field(default_factory=list, max_length=100)
    regenerate_speech: list[SpeechSelection] = Field(default_factory=list, max_length=1000)
    regenerate_speech_ids: list[UUID] = Field(default_factory=list, max_length=1000)
    regenerate_sound_ids: list[UUID] = Field(default_factory=list, max_length=800)

    @field_validator('regenerate_sound_ids')
    @classmethod
    def validate_sound_ids(cls, values):
        if len(set(values)) != len(values): raise ValueError('Sound cue IDs must be distinct')
        return values

    @field_validator('regenerate_image_scene_ids')
    @classmethod
    def validate_image_scene_ids(cls, values):
        if len(set(values)) != len(values): raise ValueError('Image scene IDs must be distinct')
        return values

    @field_validator('regenerate_speech_ids')
    @classmethod
    def validate_speech_ids(cls, values):
        if len(set(values)) != len(values): raise ValueError('Speech item IDs must be distinct')
        return values

    @field_validator('regenerate_speech')
    @classmethod
    def validate_speech_selections(cls, values):
        pairs = [(value.scene, value.segment) for value in values]
        if len(set(pairs)) != len(pairs): raise ValueError('Speech selections must be distinct')
        return values

    @field_validator('regenerate_images')
    @classmethod
    def validate_regeneration_indices(cls, values: list[int]) -> list[int]:
        if any(value < 0 for value in values) or len(set(values)) != len(values):
            raise ValueError('Scene indices must be distinct non-negative integers')
        return sorted(values)

class RetryRequest(BaseModel):
    max_images: int | None = Field(default=None, ge=0, le=1000)

class BatchJobCreate(JobCreate):
    chapter_ids: list[int] = Field(min_length=1, max_length=20)

    @model_validator(mode='after')
    def validate_batch(self):
        if any(chapter_id < 1 for chapter_id in self.chapter_ids) or len(set(self.chapter_ids)) != len(self.chapter_ids):
            raise ValueError('Chapter IDs must be distinct positive integers')
        if self.regenerate_images or self.regenerate_image_scene_ids or self.regenerate_speech or self.regenerate_speech_ids or self.regenerate_sound_ids:
            raise ValueError('Select asset regeneration separately for each episode')
        return self

class OverlapDecisionWrite(BaseModel):
    first_id: int = Field(gt=0)
    second_id: int = Field(gt=0)
    decision: Literal['retain_both', 'dismiss']

    @model_validator(mode='after')
    def distinct_facts(self):
        if self.first_id == self.second_id: raise ValueError('Choose two different facts')
        return self

class StoryFactWrite(BaseModel):
    category: Literal['character','relationship','appearance','clothing','injury','personality','development','ability','weapon','creature','location','object','event']
    subject: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=2000)
    start_chapter: int = Field(ge=1)
    end_chapter: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def validate_chapters(self):
        if self.end_chapter is not None and self.end_chapter < self.start_chapter:
            raise ValueError('End chapter cannot be before the start chapter')
        if not self.subject.strip() or not self.content.strip():
            raise ValueError('Subject and content must not be blank')
        return self
