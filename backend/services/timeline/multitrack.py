"""Version 3 timeline: scene-relative image cuts and overlapping music clips.

Visual cuts replace the previous image until the next cut or scene end. Music
clips may overlap scenes and each other, but must fit inside the episode.
"""
from typing import Literal
from uuid import UUID
from pydantic import ConfigDict, Field, model_validator
from ...schemas import Plan, VisualCut, MusicClip
from .document import TimelineDocument, document_from_plan, apply_document


class VisualCutItem(VisualCut):
    model_config = ConfigDict(extra='forbid')
    scene_id: UUID


class MusicClipItem(MusicClip):
    model_config = ConfigDict(extra='forbid')
    scene_id: UUID


class MultiTrackDocument(TimelineDocument):
    schema_version: Literal[3]
    visual_cuts: list[VisualCutItem] = Field(default_factory=list, max_length=800)
    music_clips: list[MusicClipItem] = Field(default_factory=list, max_length=800)

    @model_validator(mode='after')
    def validate_tracks(self):
        ids = {scene.id for scene in self.scenes}
        items = [*self.visual_cuts, *self.music_clips]
        if any(item.scene_id not in ids for item in items):
            raise ValueError('Track item refers to an unknown scene')
        all_ids = [*ids, *(item.id for item in self.speech), *(item.id for item in self.sound), *(item.id for item in items)]
        if len(all_ids) != len(set(all_ids)):
            raise ValueError('Timeline item IDs must be unique')
        for scene_id in ids:
            cuts = [item.offset for item in self.visual_cuts if item.scene_id == scene_id]
            if len(cuts) > 8 or cuts != sorted(set(cuts)):
                raise ValueError('Scene visual cuts must be strictly ordered and limited to eight')
            if sum(item.scene_id == scene_id for item in self.music_clips) > 8:
                raise ValueError('A scene may have at most eight music clips')
        return self


def multitrack_from_plan(plan: Plan, revision: int | None) -> MultiTrackDocument:
    data = document_from_plan(plan, revision).model_dump()
    data['schema_version'] = 3
    data['visual_cuts'] = [VisualCutItem(**cut.model_dump(), scene_id=scene.timeline_id) for scene in plan.scenes for cut in scene.visual_cuts]
    data['music_clips'] = [MusicClipItem(**clip.model_dump(), scene_id=scene.timeline_id) for scene in plan.scenes for clip in scene.music_clips]
    return MultiTrackDocument.model_validate(data)


def apply_multitrack(plan: Plan, document: MultiTrackDocument) -> Plan:
    data = document.model_dump(exclude={'visual_cuts', 'music_clips'}, exclude_unset=True)
    data['schema_version'] = 2
    base = apply_document(plan, TimelineDocument.model_validate(data)).model_dump(mode='json')
    for scene in base['scenes']:
        scene_id = UUID(scene['timeline_id'])
        scene['visual_cuts'] = [item.model_dump(mode='json', exclude={'scene_id'}) for item in document.visual_cuts if item.scene_id == scene_id]
        scene['music_clips'] = [item.model_dump(mode='json', exclude={'scene_id'}) for item in document.music_clips if item.scene_id == scene_id]
    return Plan.model_validate(base)
