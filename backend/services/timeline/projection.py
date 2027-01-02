"""Expose the current editable plan as typed, scene-relative tracks.

The projection contains no invented measured durations. A completed job's
separate timing manifest contains durations actually observed during rendering.
"""
from typing import Literal
from pydantic import BaseModel, Field
from ...schemas import Plan


class TrackItem(BaseModel):
    id: str
    scene_index: int = Field(ge=0)
    scene_id: str
    kind: Literal['visual', 'narration', 'dialogue', 'thought', 'sound', 'music']
    order: int = Field(ge=0)
    start_offset: float | None = None
    target_duration: float | None = None
    asset_id: int | None = None
    volume: float | None = Field(default=None, ge=0, le=2, allow_inf_nan=False)
    speaker: str | None = None
    text: str | None = None
    label: str = ''
    visual_prompt: str | None = None
    pause_after: float | None = None
    fade_in: float | None = None
    fade_out: float | None = None
    anchor_segment_id: str | None = None
    anchor_fraction: float | None = None


class Track(BaseModel):
    kind: Literal['visual', 'narration', 'dialogue', 'thought', 'sound', 'music']
    items: list[TrackItem]


class TimelineProjection(BaseModel):
    unit: Literal['seconds'] = 'seconds'
    timing: Literal['scene-relative'] = 'scene-relative'
    revision: int = Field(ge=0)
    tracks: list[Track]


def project_plan(plan: Plan, revision: int) -> TimelineProjection:
    tracks = {kind: [] for kind in ('visual', 'narration', 'dialogue', 'thought', 'sound', 'music')}
    for scene_index, scene in enumerate(plan.scenes):
        common = {'scene_index': scene_index, 'scene_id': scene.id}
        tracks['visual'].append(TrackItem(**common, id=f'{scene.timeline_id}:visual', kind='visual',
            order=0, start_offset=0, target_duration=scene.target_duration, asset_id=scene.image_asset_id, label=scene.description, visual_prompt=scene.visual_prompt))
        for index, segment in enumerate(scene.segments):
            tracks[segment.kind].append(TrackItem(**common, id=str(segment.id), kind=segment.kind,
                order=index, start_offset=segment.start_offset, speaker=segment.speaker, text=segment.text, volume=segment.volume, pause_after=segment.pause_after))
        for index, cue in enumerate(scene.sound_cues):
            tracks['sound'].append(TrackItem(**common, id=str(cue.id), kind='sound', order=index,
                start_offset=cue.offset, asset_id=cue.asset_id, volume=cue.volume, fade_in=cue.fade_in, fade_out=cue.fade_out, anchor_segment_id=str(cue.anchor_segment_id) if cue.anchor_segment_id else None, anchor_fraction=cue.anchor_fraction))
        tracks['music'].append(TrackItem(**common, id=f'{scene.timeline_id}:music', kind='music', order=0,
            start_offset=0, target_duration=scene.target_duration, label=scene.music_mood))
    return TimelineProjection(revision=revision, tracks=[Track(kind=kind, items=items) for kind, items in tracks.items()])
