"""Bind approved animation candidates to exact scene inputs for episode jobs."""
import hashlib
import json
from fastapi import HTTPException
from ..database.db import ROOT
from ..models import ImageAsset, PaidAnimationCandidateAttempt


def snapshot_animation_candidates(db,chapter,plan,animation_snapshot):
    selected=[scene for scene in plan.scenes if scene.animation_candidate_id is not None]
    if not selected:return animation_snapshot
    if not animation_snapshot:return animation_snapshot  # Economy renders ignore saved animation candidates.
    snapshot=json.loads(animation_snapshot)
    if snapshot.get('settings',{}).get('provider')!='runpod_hailuo':raise HTTPException(400,'The selected animation candidate requires RunPod Hailuo')
    allocations={entry['scene_id']:entry for entry in snapshot.get('allocations',[])}
    candidates={}
    for scene in selected:
        if scene.animation_takes:
            raise HTTPException(409, 'A standalone animation candidate cannot be combined with cinematic takes; remove the candidate or the takes before rendering')
        attempt=db.get(PaidAnimationCandidateAttempt,str(scene.animation_candidate_id))
        if not attempt or attempt.chapter_id!=chapter.id or attempt.scene_id!=str(scene.timeline_id) or attempt.status!='completed' or not attempt.output_path or not attempt.output_sha256:
            raise HTTPException(400,'The selected animation candidate is unavailable for this scene')
        binding=json.loads(attempt.request_json);allocation=allocations.get(str(scene.timeline_id));clips=allocation.get('clips',[]) if allocation else []
        if binding.get('settings',{}).get('go_fast',True) != snapshot.get('settings',{}).get('go_fast',True):
            raise HTTPException(409,'The animation candidate uses a different Hailuo quality setting; generate or select a compatible candidate')
        if scene.animation_candidate_seconds!=binding['clip_seconds'] or not clips or clips[0]!=binding['clip_seconds']:raise HTTPException(400,'The approved allocation must start with the candidate clip duration')
        if scene.animation_prompt!=binding['prompt'] or scene.image_asset_id!=binding['image_asset_id']:
            raise HTTPException(409,'The animation candidate no longer matches the scene image or direction')
        asset=db.get(ImageAsset,scene.image_asset_id)
        if not asset or asset.novel_id!=chapter.novel_id:raise HTTPException(400,'The candidate source illustration is unavailable')
        source=ROOT/asset.path;output=ROOT/attempt.output_path
        try:
            if source.is_symlink() or output.is_symlink() or not source.resolve().is_relative_to(ROOT.resolve()) or not output.resolve().is_relative_to(ROOT.resolve()):raise ValueError('Invalid path')
            if not source.is_file() or not output.is_file() or source.stat().st_size>6*1024*1024 or output.stat().st_size>100*1024*1024:raise ValueError('Missing candidate')
            if hashlib.sha256(source.read_bytes()).hexdigest()!=binding['image_sha256'] or hashlib.sha256(output.read_bytes()).hexdigest()!=attempt.output_sha256:raise ValueError('Changed candidate')
        except (OSError,ValueError) as exc:raise HTTPException(409,'The animation candidate or source image is missing or changed') from exc
        candidates[str(scene.timeline_id)]={'token':attempt.token,'path':attempt.output_path,'sha256':attempt.output_sha256,
                                           'image_sha256':binding['image_sha256'],'prompt':binding['prompt'],'clip_seconds':binding['clip_seconds']}
    snapshot['candidates']=candidates
    return json.dumps(snapshot)
