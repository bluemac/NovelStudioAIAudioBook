"""Validated, revisioned updates to existing scene-relative timeline items."""
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ...schemas import Plan


class ItemEdit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: UUID

    @model_validator(mode='after')
    def has_changes(self):
        if self.model_fields_set <= {'id', 'kind'}:
            raise ValueError('An item edit must contain at least one change')
        return self


class VisualEdit(ItemEdit):
    id: str = Field(pattern=r'^[0-9a-fA-F-]{36}:visual$')
    kind: Literal['visual']
    visual_prompt: str | None = None
    target_duration: float | None = Field(default=None, ge=0.1, le=3600, allow_inf_nan=False)
    image_asset_id: int | None = Field(default=None, gt=0)


class SpeechEdit(ItemEdit):
    kind: Literal['speech']
    speaker: str | None = None
    text: str | None = None
    start_offset: float | None = Field(default=None, ge=0, le=3600, allow_inf_nan=False)
    volume: float | None = Field(default=None, ge=0, le=2, allow_inf_nan=False)
    pause_after: float | None = Field(default=None, ge=0, le=5, allow_inf_nan=False)


class SoundEdit(ItemEdit):
    kind: Literal['sound']
    asset_id: int | None = Field(default=None, gt=0)
    offset: float | None = Field(default=None, ge=0, le=3600, allow_inf_nan=False)
    volume: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    fade_in: float | None = Field(default=None, ge=0, le=30, allow_inf_nan=False)
    fade_out: float | None = Field(default=None, ge=0, le=30, allow_inf_nan=False)


class TimelineWrite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0)
    edits: list[Annotated[VisualEdit | SpeechEdit | SoundEdit, Field(discriminator='kind')]] = Field(min_length=1, max_length=500)

    @model_validator(mode='after')
    def unique_targets(self):
        targets = [(e.kind, e.id) for e in self.edits]
        if len(targets) != len(set(targets)):
            raise ValueError('Each timeline item can be edited only once per request')
        return self


def apply_edits(plan: Plan, edits: list[VisualEdit | SpeechEdit | SoundEdit]) -> Plan:
    """Apply edits to a copy and validate the complete plan before persisting."""
    data = plan.model_dump(mode='json')
    targets = {}
    for scene in data['scenes']:
        targets['visual', scene['timeline_id'] + ':visual'] = scene
        targets.update({('speech', item['id']): item for item in scene['segments']})
        targets.update({('sound', item['id']): item for item in scene['sound_cues']})
    for edit in edits:
        item = targets.get((edit.kind, str(edit.id)))
        if item is None: raise ValueError(f'Timeline {edit.kind} item was not found')
        item.update(edit.model_dump(mode='json', exclude_unset=True, exclude={'id', 'kind'}))
    return Plan.model_validate(data)
