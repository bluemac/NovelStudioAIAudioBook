from typing import Literal
from decimal import Decimal
from uuid import UUID, uuid4, uuid5
from copy import deepcopy
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator, model_serializer

MAX_CHAPTER_NUMBER = 2147483647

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

class CreationAbandon(BaseModel):
    scope: str = Field(max_length=64, pattern=r'^(novel|chapter:[1-9][0-9]*|chapter-batch:[1-9][0-9]*|reference-job:[1-9][0-9]*|reference-retry:[1-9][0-9]*|recurring:[1-9][0-9]*|episode-retry:[1-9][0-9]*|episode-job:[1-9][0-9]*)$')

class CreationResolve(CreationAbandon):
    acknowledge_manual_review: Literal[True]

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
    number: int = Field(ge=1, le=MAX_CHAPTER_NUMBER)
    text: str = Field(min_length=1, max_length=200000)

    @field_validator('title', 'text')
    @classmethod
    def require_content(cls, value: str) -> str:
        if not value.strip(): raise ValueError('Chapter title and text cannot be blank')
        return value
class ChapterSourceUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=200000)
    expected_revision: int = Field(ge=0, le=9223372036854775806)

    @field_validator('title', 'text')
    @classmethod
    def require_content(cls, value: str) -> str:
        if not value.strip(): raise ValueError('Chapter title and text cannot be blank')
        return value

class ChapterBatchCreate(BaseModel):
    chapters: list[ChapterCreate] = Field(min_length=1, max_length=20)

    @model_validator(mode='after')
    def unique_numbers(self):
        numbers=[chapter.number for chapter in self.chapters]
        if len(numbers)!=len(set(numbers)): raise ValueError('Episode numbers must be unique')
        return self

class Segment(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    kind: Literal['narration', 'dialogue', 'thought']
    speaker: str = Field(min_length=1, max_length=200)
    speaker_needs_review: bool = False
    director_needs_review: bool = False
    text: str = Field(min_length=1, max_length=200000)
    subtitle_text: str | None = Field(default=None, max_length=200000)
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
    anchor_segment_id: UUID | None = Field(default=None, description='Optional speech item whose measured start anchors this cue')
    anchor_fraction: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False, description='Approximate position within measured speech')
    asset_id: int = Field(gt=0)
    offset: float = Field(default=0, ge=0, le=3600, allow_inf_nan=False)
    volume: float = Field(default=0.4, ge=0, le=1, allow_inf_nan=False)
    fade_in: float = Field(default=0, ge=0, le=30, allow_inf_nan=False)
    fade_out: float = Field(default=0, ge=0, le=30, allow_inf_nan=False)

    @model_serializer(mode='wrap')
    def omit_unused_anchor_fraction(self, handler):
        data = handler(self)
        if self.anchor_fraction is None: data.pop('anchor_fraction', None)
        return data

    @model_validator(mode='after')
    def fraction_requires_segment(self):
        if self.anchor_fraction is not None and self.anchor_segment_id is None:
            raise ValueError('A sound timing fraction requires a speech anchor')
        return self
class VisualCut(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    offset: float = Field(gt=0, le=3600, allow_inf_nan=False)
    image_asset_id: int = Field(gt=0)
    camera: str = Field(default='slow zoom', max_length=200)

class MusicClip(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    asset_id: int = Field(gt=0)
    offset: float = Field(default=0, ge=0, le=3600, allow_inf_nan=False)
    duration: float = Field(gt=0, le=3600, allow_inf_nan=False)
    volume: float = Field(default=0.3, ge=0, le=1, allow_inf_nan=False)
    fade_in: float = Field(default=0, ge=0, le=30, allow_inf_nan=False)
    fade_out: float = Field(default=0, ge=0, le=30, allow_inf_nan=False)

    @model_validator(mode='after')
    def valid_fades(self):
        if self.fade_in + self.fade_out > self.duration:
            raise ValueError('Music fades cannot exceed clip duration')
        return self

class AnimationTake(BaseModel):
    """Optional scene-relative direction; timing remains approximate."""
    start: float = Field(ge=0, le=3600, allow_inf_nan=False)
    end: float = Field(gt=0, le=3600, allow_inf_nan=False)
    motion_prompt: str = Field(min_length=1, max_length=2000)
    anchor_segment_id: UUID | None = None
    anchor_fraction: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    continuity: str = Field(default='', max_length=500)

    @model_validator(mode='after')
    def valid_interval(self):
        if self.end <= self.start: raise ValueError('Animation take end must follow start')
        return self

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
    parallax_mask_asset_id: int | None = Field(default=None, gt=0, description='Optional user-supplied foreground mask for experimental still-image parallax')
    reference_item_id: int | None = Field(default=None, gt=0, description='Approved chapter-valid character reference for image-to-image generation')
    animation_prompt: str = ''
    animation_takes: list[AnimationTake] = Field(default_factory=list, max_length=100)
    animation_candidate_id: UUID | None = None
    animation_candidate_seconds: Literal[6,10] | None = None
    camera: str = 'slow zoom'
    transition: Literal['cut', 'fade'] = 'cut'
    visual_crossfade_to_next: float = Field(default=0, ge=0, le=2, allow_inf_nan=False, description='Visual-only blend into the next scene in seconds; speech timing is unchanged')
    overlap_to_next: float = Field(default=0, ge=0, le=2, allow_inf_nan=False, description='Audio and visual overlap with next scene; speech must be outside the overlap')
    sound_gain: float = Field(default=1, ge=0, le=2, allow_inf_nan=False)
    sound_effects: list[str] = []
    sound_cues: list[SoundCue] = Field(default_factory=list, max_length=8)
    visual_cuts: list[VisualCut] = Field(default_factory=list, max_length=8)
    music_clips: list[MusicClip] = Field(default_factory=list, max_length=8)
    visual_effects: list[Literal['particles', 'animated_lighting']] = Field(default_factory=list)
    music_mood: str = 'atmospheric'
    # Legacy plans may contain negative estimates; preserve them for revision
    # reads, but non-finite values cannot form a valid timeline or JSON response.
    estimated_duration: float = Field(default=0, allow_inf_nan=False)
    target_duration: float | None = Field(default=None, ge=0.1, le=3600, allow_inf_nan=False, description='Minimum scene duration in seconds; must not truncate measured speech')
    animation_priority: int = Field(default=0, ge=0, le=10)
    continuity: str = ''

    @model_serializer(mode='wrap')
    def omit_empty_animation_takes(self, handler):
        data = handler(self)
        if not self.animation_takes: data.pop('animation_takes', None)
        return data

    @model_validator(mode='after')
    def validate_track_offsets(self):
        if (self.animation_candidate_id is None)!=(self.animation_candidate_seconds is None):
            raise ValueError('Animation candidate and clip duration must be selected together')
        segment_ids={segment.id for segment in self.segments}
        if any(take.anchor_segment_id is not None and take.anchor_segment_id not in segment_ids for take in self.animation_takes):
            raise ValueError('Animation take anchor must refer to a segment in the same scene')
        if any(a.end > b.start for a,b in zip(self.animation_takes, self.animation_takes[1:])):
            raise ValueError('Animation takes must be ordered and non-overlapping')
        if any(cue.anchor_segment_id is not None and cue.anchor_segment_id not in segment_ids for cue in self.sound_cues):
            raise ValueError('Sound cue anchor must refer to a segment in the same scene')
        if self.parallax_mask_asset_id is not None and (self.image_asset_id is None or self.visual_cuts):
            raise ValueError('Parallax requires an uploaded opening illustration and no visual cuts')
        offsets = [cut.offset for cut in self.visual_cuts]
        if offsets != sorted(set(offsets)):
            raise ValueError('Visual cuts must have strictly increasing offsets')
        if self.target_duration is not None and any(item.offset >= self.target_duration for item in [*self.visual_cuts, *self.music_clips]):
            raise ValueError('Track item starts outside the scene target duration')
        return self

    @field_validator('visual_crossfade_to_next', 'overlap_to_next')
    @classmethod
    def crossfade_has_visible_duration(cls, value):
        if 0 < value < 0.1:
            raise ValueError('A visual crossfade must be at least 0.1 seconds')
        return value

class Plan(BaseModel):
    production_mode: Literal['preserve', 'abridged'] = 'preserve'
    music_source: Literal['novel', 'placeholder', 'silence'] = 'novel'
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
            for kind in ('segments', 'sound_cues', 'visual_cuts', 'music_clips'):
                items = scene.get(kind, [])
                if not isinstance(items, list): continue
                for index, item in enumerate(items):
                    if isinstance(item, dict) and 'id' not in item:
                        item['id'] = str(uuid5(namespace, f'{scope}:{kind}:{index}'))
        return result

    @model_validator(mode='after')
    def unique_item_ids(self):
        ids = [scene.timeline_id for scene in self.scenes] + [item.id for scene in self.scenes for item in [*scene.segments, *scene.sound_cues, *scene.visual_cuts, *scene.music_clips]]
        if len(ids) != len(set(ids)): raise ValueError('Timeline item IDs must be unique within the plan')
        if self.scenes[-1].overlap_to_next: raise ValueError('The last scene cannot overlap a following scene')
        if any(scene.overlap_to_next for scene in self.scenes) and any(scene.visual_crossfade_to_next for scene in self.scenes):
            raise ValueError('True scene overlaps cannot be combined with visual-only crossfades in the same episode')
        return self
class PlanRevisionWrite(BaseModel):
    expected_revision: int = Field(ge=0)
    plan: Plan

class LocalProviderConfig(BaseModel):
    model_config = ConfigDict(extra='forbid')
    continuity_provider: Literal['mock', 'ollama', 'local_chat'] | None = None
    ollama_url: str | None = Field(default=None, max_length=300)
    ollama_model: str | None = Field(default=None, max_length=200)
    vision_model: str | None = Field(default=None, max_length=200)
    dialogue_model: str | None = Field(default=None, max_length=200)
    local_chat_url: str | None = Field(default=None, max_length=300)
    local_chat_model: str | None = Field(default=None, max_length=200)
    voice_local_url: str | None = Field(default=None, max_length=300)
    voice_local_model_revision: str | None = Field(default=None, max_length=100)
    comfyui_url: str | None = Field(default=None, max_length=300)
    comfyui_checkpoint: str | None = Field(default=None, max_length=200)
    comfyui_model_revision: str | None = Field(default=None, max_length=100)
    video_local_url: str | None = Field(default=None, max_length=300)
    video_local_model_revision: str | None = Field(default=None, max_length=100)
    video_comfy_checkpoint: str | None = Field(default=None, max_length=200)
    lip_sync_local_url: str | None = Field(default=None, max_length=300)
    lip_sync_model_revision: str | None = Field(default=None, max_length=100)
    sound_local_url: str | None = Field(default=None, max_length=300)
    sound_local_model_revision: str | None = Field(default=None, max_length=100)
    piper_voice_map: dict[str, str] | None = Field(default=None, max_length=6)
    piper_engine_revision: str | None = Field(default=None, max_length=100)
    runpod_image_endpoint_id: str | None = Field(default=None,max_length=128)
    runpod_image_checkpoint: str | None = Field(default=None,max_length=200)
    runpod_image_model_revision: str | None = Field(default=None,max_length=100)
    runpod_director_endpoint_id: str | None = Field(default=None,max_length=128)
    runpod_director_model: str | None = Field(default=None,max_length=200)
    runpod_video_quality: Literal['fast','quality'] | None = None

    @field_validator('runpod_image_endpoint_id','runpod_director_endpoint_id')
    @classmethod
    def runpod_endpoint_id(cls,value):
        import re
        if value is None or not value.strip():return None
        value=value.strip()
        if value.lower().startswith(('rpa_','sk-')) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',value):
            raise ValueError('Enter a RunPod endpoint ID, not an API credential')
        return value

    @field_validator('runpod_image_checkpoint','runpod_image_model_revision','runpod_director_model')
    @classmethod
    def runpod_model_value(cls,value):
        import re
        if value is None or not value.strip():return None
        value=value.strip()
        if (value.lower().startswith(('rpa_','sk-')) or re.search(r'(?:rpa_[A-Za-z0-9_-]{12,}|sk-[A-Za-z0-9_-]{12,})',value,re.I)
                or any(ord(char)<32 for char in value)):
            raise ValueError('Enter a model identifier, not an API credential')
        return value

    @field_validator('ollama_url', 'local_chat_url', 'voice_local_url', 'comfyui_url', 'video_local_url', 'lip_sync_local_url', 'sound_local_url')
    @classmethod
    def local_origin(cls, value):
        if not value or not value.strip(): return None
        value = value.strip()
        from urllib.parse import urlsplit
        parts = urlsplit(value)
        if parts.scheme != 'http' or parts.hostname not in ('localhost', '127.0.0.1', 'host.docker.internal') or parts.username or parts.password or parts.path not in ('', '/') or parts.query or parts.fragment:
            raise ValueError('Local URL must be a localhost HTTP origin without credentials or a path')
        try: parts.port
        except ValueError as exc: raise ValueError('Local URL has an invalid port') from exc
        return value.rstrip('/')

    @field_validator('ollama_model', 'vision_model', 'dialogue_model', 'local_chat_model', 'voice_local_model_revision', 'comfyui_checkpoint', 'comfyui_model_revision', 'video_local_model_revision', 'video_comfy_checkpoint', 'lip_sync_model_revision', 'sound_local_model_revision', 'piper_engine_revision')
    @classmethod
    def clean_local_value(cls, value): return value.strip() or None if value is not None else None

    @field_validator('piper_voice_map')
    @classmethod
    def valid_piper_voice_map(cls, value):
        if not value: return None
        from pathlib import PurePosixPath, PureWindowsPath
        voices = {'en-us', 'en-sc', 'en-westindies', 'en-uk-north', 'en-uk-rp', 'en'}
        if set(value) != voices: raise ValueError('Map every application voice ID')
        for name in value.values():
            if not name or len(name) > 300 or PurePosixPath(name).is_absolute() or PureWindowsPath(name).is_absolute() or '..' in PurePosixPath(name).parts or '..' in PureWindowsPath(name).parts:
                raise ValueError('Piper model names must be relative paths within the model directory')
        return value

class ProviderPreferencesWrite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int | None = Field(default=None, ge=0)
    director: Literal['mock', 'ollama', 'local_chat', 'runpod', 'openai', 'anthropic'] | None = None
    voice: Literal['system', 'local_http', 'piper', 'elevenlabs', 'runpod_voice', 'openai_realtime'] | None = None
    image: Literal['mock', 'comfyui', 'openai', 'runpod'] | None = None
    video: Literal['none', 'local_http', 'comfyui_svd', 'runpod_hailuo', 'runway_kling'] | None = None
    lip_sync: Literal['none', 'local_http'] | None = None
    local_config: LocalProviderConfig = Field(default_factory=LocalProviderConfig)

class PlanningRatesWrite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int | None = Field(default=None, ge=0)
    llm_per_1000_tokens: Decimal | None = Field(default=None, ge=0, le=10000, max_digits=11, decimal_places=6, allow_inf_nan=False)
    voice_per_1000_characters: Decimal | None = Field(default=None, ge=0, le=10000, max_digits=11, decimal_places=6, allow_inf_nan=False)
    image_per_image: Decimal | None = Field(default=None, ge=0, le=10000, max_digits=11, decimal_places=6, allow_inf_nan=False)
    video_per_second: Decimal | None = Field(default=None, ge=0, le=10000, max_digits=11, decimal_places=6, allow_inf_nan=False)
    sound_per_second: Decimal | None = Field(default=None, ge=0, le=10000, max_digits=11, decimal_places=6, allow_inf_nan=False)

class SoundMetadataWrite(BaseModel):
    creator: str = Field(default='', max_length=200)
    source_description: str = Field(default='', max_length=500)
    license_description: str = Field(default='', max_length=500)
    attribution: str = Field(default='', max_length=1000)

    @field_validator('creator', 'source_description', 'license_description', 'attribution')
    @classmethod
    def strip_metadata(cls, value): return value.strip()

class MusicMetadataWrite(SoundMetadataWrite):
    expected_music_path: str = Field(min_length=1, max_length=1000)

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

class LocalSoundCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1, max_length=2000)
    duration: float = Field(default=3, ge=0.5, le=10, allow_inf_nan=False)
    seed: int = Field(default=0, ge=0, le=2147483647)

    @field_validator('name', 'prompt')
    @classmethod
    def nonblank(cls, value):
        value=value.strip()
        if not value: raise ValueError('Name and prompt cannot be blank')
        return value

class CharacterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)

    @field_validator('name')
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value: raise ValueError('Character name cannot be blank')
        return value


class CharacterUpdate(BaseModel):
    expected_revision: int | None = Field(default=None, ge=0, le=9223372036854775807)
    description: str = ''
    voice_id: str = Field(min_length=1, max_length=100)
    speaking_rate: float | None = Field(default=None, ge=0.65, le=1.5, allow_inf_nan=False)
    voice_provider: Literal['system', 'local_http', 'piper', 'elevenlabs', 'runpod_voice', 'openai_realtime'] | None = None
class CharacterProfileWrite(BaseModel):
    expected_revision: int | None = Field(default=None, ge=0)
    appearance: str = Field(default='', max_length=2000)
    apparent_age: str = Field(default='', max_length=200)
    personality: str = Field(default='', max_length=2000)
    hair: str = Field(default='', max_length=500)
    eyes: str = Field(default='', max_length=500)
    clothing: str = Field(default='', max_length=2000)
    abilities: str = Field(default='', max_length=2000)
    relationships: str = Field(default='', max_length=2000)
    voice_description: str = Field(default='', max_length=1000)

class CharacterAliasWrite(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    known_from: int | None = Field(default=None, ge=1, le=MAX_CHAPTER_NUMBER)
    expected_revision: int | None = Field(default=None, ge=0)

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
    start_chapter: int | None = Field(default=None, ge=1, le=MAX_CHAPTER_NUMBER)
    end_chapter: int | None = Field(default=None, ge=1, le=MAX_CHAPTER_NUMBER)
    expected_revision: int | None = Field(default=None, ge=0)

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
    paid_confirmed: bool = False
    scheduled_at: AwareDatetime | None = None
    approval_expires_at: AwareDatetime | None = None
    animation_mode: Literal['economy', 'cinematic', 'full'] = 'economy'
    lip_sync: bool = False
    lip_sync_authorized: bool = False
    max_animated_seconds: float = Field(default=0, ge=0, le=3600, allow_inf_nan=False)
    max_animation_cost_micros: int = Field(default=0, ge=0, le=1000000000000)
    animation_estimate_token: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')
    expected_plan_revision: int | None = Field(default=None, ge=0)
    max_cost: Decimal = Field(default=Decimal('0'), ge=0, le=1000000, max_digits=13, decimal_places=6)
    approved_estimate_token: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')
    max_images: int = Field(default=100, ge=0, le=1000)
    resolution: Literal['preview', '720p', '1080p', '4k'] = '720p'
    render_quality: Literal['fast', 'balanced', 'high'] = 'fast'
    video_encoder: Literal['libx264', 'h264_videotoolbox'] = 'libx264'
    embed_subtitles: bool = False
    normalize_audio: bool = False
    aspect_ratio: Literal['16:9', '9:16'] = '16:9'
    music_volume: float = Field(default=0.15, ge=0, le=1, allow_inf_nan=False)
    ducking_ratio: float = Field(default=8, ge=1, le=20, allow_inf_nan=False)
    narrator_volume: float = Field(default=1.0, ge=0, le=2, allow_inf_nan=False)
    regenerate_images: list[int] = Field(default_factory=list, max_length=100)
    regenerate_image_scene_ids: list[UUID] = Field(default_factory=list, max_length=100)
    regenerate_animation_scene_ids: list[UUID] = Field(default_factory=list, max_length=100)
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

    @field_validator('regenerate_animation_scene_ids')
    @classmethod
    def validate_animation_scene_ids(cls, values):
        if len(set(values)) != len(values): raise ValueError('Animation scene IDs must be distinct')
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
        if self.regenerate_images or self.regenerate_image_scene_ids or self.regenerate_animation_scene_ids or self.regenerate_speech or self.regenerate_speech_ids or self.regenerate_sound_ids:
            raise ValueError('Select asset regeneration separately for each episode')
        return self

class OverlapDecisionWrite(BaseModel):
    first_id: int = Field(gt=0)
    second_id: int = Field(gt=0)
    decision: Literal['retain_both', 'dismiss']
    expected_signature: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')
    expected_review_version: str | None = Field(default=None, pattern=r'^(none|[1-9][0-9]*:[0-9]+)$', max_length=50)

    @model_validator(mode='after')
    def distinct_facts(self):
        if self.first_id == self.second_id: raise ValueError('Choose two different facts')
        return self

class StoryEntityCreate(BaseModel):
    category: Literal['character', 'location', 'object', 'creature', 'event', 'ability']
    name: str = Field(min_length=1, max_length=200)
    known_from: int = Field(ge=1, le=MAX_CHAPTER_NUMBER)
    character_id: int | None = Field(default=None, gt=0)

    @model_validator(mode='after')
    def character_category(self):
        if self.character_id is not None and self.category != 'character': raise ValueError('Only character entities may refer to a character')
        return self

    @field_validator('name')
    @classmethod
    def clean_name(cls, value):
        value = ' '.join(value.split())
        if not value: raise ValueError('Entity name cannot be blank')
        return value

class StoryEntityLinkWrite(BaseModel):
    entity_id: int = Field(gt=0)

class StoryFactWrite(BaseModel):
    category: Literal['character','relationship','appearance','clothing','injury','personality','development','ability','weapon','creature','location','object','event']
    subject: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=2000)
    start_chapter: int = Field(ge=1, le=MAX_CHAPTER_NUMBER)
    end_chapter: int | None = Field(default=None, ge=1, le=MAX_CHAPTER_NUMBER)

    @model_validator(mode='after')
    def validate_chapters(self):
        if self.end_chapter is not None and self.end_chapter < self.start_chapter:
            raise ValueError('End chapter cannot be before the start chapter')
        if not self.subject.strip() or not self.content.strip():
            raise ValueError('Subject and content must not be blank')
        return self


class StoryFactUpdate(StoryFactWrite):
    expected_revision: int | None = Field(default=None, ge=0)


class ProposalAccept(StoryFactWrite):
    entity_id: int | None = Field(default=None, gt=0)
    expected_revision: int | None = Field(default=None, ge=0, le=9223372036854775807)
