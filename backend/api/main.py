import asyncio
from contextlib import suppress
import hashlib
import tempfile
import io
import json
import os
from pathlib import Path
from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import select, update, delete, or_, func
from sqlalchemy.exc import IntegrityError
from ..database.db import ROOT, Session
from ..models import Novel, Chapter, Character, Job, UsageReservation, StoryFact, SoundAsset, ImageAsset, CharacterReference, CharacterProfile, CharacterAlias, ContinuityProposal, OverlapDecision, CharacterReferenceItem, PlanRevision
from ..schemas import NovelCreate, NovelStyleUpdate, ChapterCreate, SyntheticSoundCreate, CharacterUpdate, CharacterReferenceUpdate, ReferenceItemWrite, CharacterProfileWrite, CharacterAliasWrite, Plan, PlanRevisionWrite, JobCreate, BatchJobCreate, RetryRequest, StoryFactWrite, OverlapDecisionWrite
from ..providers.director import configured_director
from ..agents.continuity.memory import context_for_chapter, possible_overlaps, pair_signature
from ..agents.continuity.extraction import configured_extractor, validate_sources
from ..jobs.state import matches_plan
from ..providers.media import VOICES, speech
from ..providers.image import configured_image_settings
from ..services.music import store_music
from ..services.sound_synthesis import synthesize_sound
from ..services.images import store_image
from ..services.characters import name_index, normalize_name, suggest_characters
from ..services.timeline.projection import project_plan
from ..services.provider_status import provider_status
from ..services.imports import read_chapter
from ..services.costing.budget import dollars_to_micros, configured_monthly_limit, monthly_reserved, paid_generation_enabled

app = FastAPI(title='NovelStudio AI', version='0.1.0')
app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'], allow_methods=['*'], allow_headers=['*'])
def obj(x): return {c.name: getattr(x, c.name) for c in x.__table__.columns if c.name not in ('plan_snapshot', 'voices_snapshot', 'voice_rates_snapshot', 'image_config', 'sound_snapshot', 'regenerated_sounds', 'image_assets_snapshot')}
def normalized_plan_json(value):
    if not value: return value
    try: return Plan.model_validate_json(value).model_dump_json()
    except ValueError: return value

def require(db, cls, id):
    item = db.get(cls, id)
    if not item: raise HTTPException(404, f'{cls.__name__} not found')
    return item
@app.get('/api/health')
def health(): return {'status':'ok', 'providers': {'director':os.environ.get('DIRECTOR_PROVIDER', 'mock'), 'voice':'offline system speech', 'image':os.environ.get('IMAGE_PROVIDER', 'mock'), 'video':'local FFmpeg', 'sound':'local procedural and uploaded audio'}}
@app.get('/api/providers/status')
def check_provider_status(): return provider_status()
@app.get('/api/novels')
def novels():
    with Session() as db: return [obj(x) for x in db.scalars(select(Novel).order_by(Novel.id.desc()))]
@app.post('/api/novels', status_code=201)
def create_novel(data: NovelCreate):
    with Session() as db:
        x = Novel(**data.model_dump()); db.add(x); db.commit(); return obj(x)

@app.patch('/api/novels/{novel_id}/style')
def update_novel_style(novel_id: int, data: NovelStyleUpdate):
    with Session() as db:
        novel = require(db, Novel, novel_id)
        novel.style = data.style; db.commit(); return obj(novel)
@app.post('/api/novels/{novel_id}/music')
async def upload_music(novel_id: int, file: UploadFile = File(...)):
    with Session() as db: require(db, Novel, novel_id)
    path = await store_music(novel_id, file)
    with Session() as db:
        novel = require(db, Novel, novel_id); novel.music_path = path; db.commit(); return obj(novel)

@app.delete('/api/novels/{novel_id}/music')
def remove_music(novel_id: int):
    # Retain content-addressed files so old jobs remain reproducible.
    with Session() as db:
        novel = require(db, Novel, novel_id); novel.music_path = None; db.commit(); return obj(novel)

@app.get('/api/novels/{novel_id}/sounds')
def sound_library(novel_id: int):
    with Session() as db:
        require(db, Novel, novel_id)
        return [obj(sound) for sound in db.scalars(select(SoundAsset).where(SoundAsset.novel_id == novel_id).order_by(SoundAsset.id.desc()))]

@app.post('/api/novels/{novel_id}/sounds', status_code=201)
async def upload_sound(novel_id: int, file: UploadFile = File(...), name: str = Form(..., min_length=1, max_length=200)):
    name = name.strip()
    if not name: raise HTTPException(400, 'Sound effect name cannot be blank')
    with Session() as db: require(db, Novel, novel_id)
    path = await store_music(novel_id, file, kind='sounds')
    with Session() as db:
        require(db, Novel, novel_id)
        sound = SoundAsset(novel_id=novel_id, name=name, path=path)
        db.add(sound); db.commit(); return obj(sound)

@app.post('/api/novels/{novel_id}/sounds/synthesize', status_code=201)
def create_synthetic_sound(novel_id: int, data: SyntheticSoundCreate):
    with Session() as db: require(db, Novel, novel_id)
    path, config = synthesize_sound(novel_id, data.kind, data.duration, data.seed)
    with Session() as db:
        require(db, Novel, novel_id)
        sound = SoundAsset(novel_id=novel_id, name=data.name, path=path, source_type='procedural', generation_json=config)
        db.add(sound); db.commit(); return obj(sound)

@app.get('/api/sounds/{sound_id}/file')
def sound_file(sound_id: int):
    with Session() as db:
        sound = require(db, SoundAsset, sound_id)
        path = (ROOT / sound.path).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file(): raise HTTPException(404, 'Sound effect file not found')
        return FileResponse(path, filename=path.name, content_disposition_type='inline')

@app.get('/api/novels/{novel_id}/images')
def image_library(novel_id: int):
    with Session() as db:
        require(db, Novel, novel_id)
        return [obj(image) for image in db.scalars(select(ImageAsset).where(ImageAsset.novel_id == novel_id).order_by(ImageAsset.id.desc()))]

@app.post('/api/novels/{novel_id}/images', status_code=201)
async def upload_image(novel_id: int, file: UploadFile = File(...), name: str = Form(..., min_length=1, max_length=200)):
    name = name.strip()
    if not name: raise HTTPException(400, 'Illustration name cannot be blank')
    with Session() as db: require(db, Novel, novel_id)
    path = await store_image(novel_id, file)
    with Session() as db:
        require(db, Novel, novel_id)
        image = ImageAsset(novel_id=novel_id, name=name, path=path)
        db.add(image); db.commit(); return obj(image)

@app.get('/api/images/{image_id}/file')
def image_file(image_id: int):
    with Session() as db:
        image = require(db, ImageAsset, image_id)
        path = (ROOT / image.path).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file(): raise HTTPException(404, 'Illustration file not found')
        return FileResponse(path, media_type='image/png', filename=path.name, content_disposition_type='inline')

@app.get('/api/novels/{novel_id}/chapters')
def chapters(novel_id: int, q: str = ''):
    with Session() as db:
        require(db, Novel, novel_id)
        query = select(Chapter).where(Chapter.novel_id == novel_id)
        if q: query = query.where(Chapter.title.contains(q))
        return [{**obj(x), 'plan': normalized_plan_json(x.plan)} for x in db.scalars(query.order_by(Chapter.number))]
@app.post('/api/novels/{novel_id}/chapters', status_code=201)
def create_chapter(novel_id: int, data: ChapterCreate):
    with Session() as db:
        require(db, Novel, novel_id)
        if db.scalar(select(Chapter).where(Chapter.novel_id == novel_id, Chapter.number == data.number)): raise HTTPException(409, 'Episode number already exists')
        x = Chapter(novel_id=novel_id, **data.model_dump()); db.add(x)
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'Episode number already exists') from exc
        return obj(x)
@app.post('/api/novels/{novel_id}/import', status_code=201)
async def import_file(novel_id: int, file: UploadFile = File(...), number: int = Query(default=1, ge=1)):
    return create_chapter(novel_id, await read_chapter(file, number))

@app.post('/api/novels/{novel_id}/import-many', status_code=201)
async def import_files(novel_id: int, files: list[UploadFile] = File(...), number: int = Query(default=1, ge=1)):
    if not 1 <= len(files) <= 20: raise HTTPException(400, 'Import between 1 and 20 files at a time')
    with Session() as db: require(db, Novel, novel_id)
    parsed = [await read_chapter(file, number + index) for index, file in enumerate(files)]
    with Session() as db:
        require(db, Novel, novel_id)
        records = [Chapter(novel_id=novel_id, **chapter.model_dump()) for chapter in parsed]
        db.add_all(records)
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'An episode number is already in use; no files were imported') from exc
        return [obj(record) for record in records]

@app.get('/api/novels/{novel_id}/story-facts')
def story_facts(novel_id: int):
    with Session() as db:
        require(db, Novel, novel_id)
        return [obj(fact) for fact in db.scalars(select(StoryFact).where(StoryFact.novel_id == novel_id).order_by(StoryFact.start_chapter.desc(), StoryFact.id.desc()))]

@app.get('/api/novels/{novel_id}/story-fact-overlaps')
def story_fact_overlaps(novel_id: int):
    with Session() as db:
        require(db, Novel, novel_id)
        return possible_overlaps(db, novel_id)

@app.get('/api/novels/{novel_id}/story-fact-decisions')
def story_fact_decisions(novel_id: int):
    with Session() as db:
        require(db, Novel, novel_id)
        decisions = list(db.scalars(select(OverlapDecision).where(OverlapDecision.novel_id == novel_id)))
        result = []
        for decision in decisions:
            first, second = db.get(StoryFact, decision.first_id), db.get(StoryFact, decision.second_id)
            if first and second:
                result.append({**obj(decision), 'current':decision.signature == pair_signature(first, second),
                               'first':obj(first), 'second':obj(second)})
        return result

@app.post('/api/novels/{novel_id}/story-fact-decisions')
def decide_story_fact_overlap(novel_id: int, data: OverlapDecisionWrite):
    with Session() as db:
        require(db, Novel, novel_id)
        first_id, second_id = sorted([data.first_id, data.second_id])
        first, second = require(db, StoryFact, first_id), require(db, StoryFact, second_id)
        if first.novel_id != novel_id or second.novel_id != novel_id:
            raise HTTPException(404, 'Facts not found in this novel')
        if (first.category != second.category or first.subject.strip().lower() != second.subject.strip().lower()
            or first.content.strip().lower() == second.content.strip().lower()
            or (first.end_chapter is not None and first.end_chapter < second.start_chapter)
            or (second.end_chapter is not None and second.end_chapter < first.start_chapter)):
            raise HTTPException(400, 'These facts are not an overlapping pair')
        decision = db.scalar(select(OverlapDecision).where(OverlapDecision.first_id == first_id, OverlapDecision.second_id == second_id))
        if not decision:
            decision = OverlapDecision(novel_id=novel_id, first_id=first_id, second_id=second_id)
            db.add(decision)
        decision.signature = pair_signature(first, second); decision.decision = data.decision
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'This pair was already reviewed; refresh and retry') from exc
        return obj(decision)

@app.delete('/api/novels/{novel_id}/story-fact-decisions/{decision_id}', status_code=204)
def reopen_story_fact_overlap(novel_id: int, decision_id: int):
    from fastapi import Response
    with Session() as db:
        require(db, Novel, novel_id)
        decision = require(db, OverlapDecision, decision_id)
        if decision.novel_id != novel_id: raise HTTPException(404, 'Decision not found in this novel')
        db.delete(decision); db.commit()
    return Response(status_code=204)

@app.post('/api/novels/{novel_id}/story-facts', status_code=201)
def create_story_fact(novel_id: int, data: StoryFactWrite):
    with Session() as db:
        require(db, Novel, novel_id)
        fact = StoryFact(novel_id=novel_id, **data.model_dump()); db.add(fact); db.commit(); return obj(fact)

@app.put('/api/story-facts/{fact_id}')
def update_story_fact(fact_id: int, data: StoryFactWrite):
    with Session() as db:
        fact = require(db, StoryFact, fact_id)
        for key, value in data.model_dump().items(): setattr(fact, key, value)
        db.commit(); return obj(fact)

@app.delete('/api/story-facts/{fact_id}', status_code=204)
def delete_story_fact(fact_id: int):
    from fastapi import Response
    with Session() as db:
        fact = require(db, StoryFact, fact_id)
        db.execute(delete(OverlapDecision).where(or_(OverlapDecision.first_id == fact_id, OverlapDecision.second_id == fact_id)))
        db.execute(update(ContinuityProposal).where(ContinuityProposal.accepted_fact_id == fact_id).values(accepted_fact_id=None))
        db.delete(fact); db.commit()
    return Response(status_code=204)

def proposal_object(proposal):
    return {'id':proposal.id, 'chapter_id':proposal.chapter_id, 'status':proposal.status,
            'accepted_fact_id':proposal.accepted_fact_id, 'data':json.loads(proposal.data_json)}

@app.get('/api/chapters/{chapter_id}/continuity-proposals')
def list_continuity_proposals(chapter_id: int):
    with Session() as db:
        require(db, Chapter, chapter_id)
        return [proposal_object(p) for p in db.scalars(select(ContinuityProposal).where(ContinuityProposal.chapter_id == chapter_id).order_by(ContinuityProposal.id))]

@app.post('/api/chapters/{chapter_id}/continuity-proposals')
def extract_continuity_proposals(chapter_id: int):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        try:
            proposals = configured_extractor().extract(chapter, context_for_chapter(db, chapter))
            validate_sources(proposals, chapter)
        except Exception as exc:
            raise HTTPException(502, f'Continuity extraction failed: {exc}') from exc
        existing = {p.fingerprint for p in db.scalars(select(ContinuityProposal).where(ContinuityProposal.chapter_id == chapter_id))}
        for fact in proposals.facts:
            data = fact.model_dump_json()
            fingerprint = hashlib.sha256(data.encode()).hexdigest()
            if fingerprint not in existing:
                db.add(ContinuityProposal(chapter_id=chapter_id, fingerprint=fingerprint, data_json=data))
                existing.add(fingerprint)
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'Another extraction saved proposals; refresh and retry') from exc
        return [proposal_object(p) for p in db.scalars(select(ContinuityProposal).where(ContinuityProposal.chapter_id == chapter_id).order_by(ContinuityProposal.id))]

@app.post('/api/continuity-proposals/{proposal_id}/accept')
def accept_continuity_proposal(proposal_id: int, data: StoryFactWrite):
    with Session() as db:
        proposal = require(db, ContinuityProposal, proposal_id)
        chapter = require(db, Chapter, proposal.chapter_id)
        if data.start_chapter < chapter.number: raise HTTPException(400, 'A fact cannot start before its source chapter')
        if proposal.status == 'accepted':
            fact = db.get(StoryFact, proposal.accepted_fact_id) if proposal.accepted_fact_id else None
            if fact: return obj(fact)
            raise HTTPException(409, 'This proposal was already accepted; its fact no longer exists')
        claimed = db.execute(update(ContinuityProposal).where(ContinuityProposal.id == proposal_id, ContinuityProposal.status == 'pending').values(status='accepting'))
        if not claimed.rowcount: raise HTTPException(409, 'Proposal has already been reviewed')
        fact = StoryFact(novel_id=chapter.novel_id, **data.model_dump()); db.add(fact); db.flush()
        proposal.status = 'accepted'; proposal.accepted_fact_id = fact.id; db.commit()
        return obj(fact)

@app.post('/api/continuity-proposals/{proposal_id}/reject')
def reject_continuity_proposal(proposal_id: int):
    with Session() as db:
        require(db, ContinuityProposal, proposal_id)
        result = db.execute(update(ContinuityProposal).where(ContinuityProposal.id == proposal_id, ContinuityProposal.status == 'pending').values(status='rejected'))
        if not result.rowcount: raise HTTPException(409, 'Proposal has already been reviewed')
        db.commit(); return {'status':'rejected'}

@app.get('/api/chapters/{chapter_id}/story-context')
def story_context(chapter_id: int):
    with Session() as db: return context_for_chapter(db, require(db, Chapter, chapter_id))

def resolve_plan_characters(db, novel_id: int, plan: Plan):
    characters = list(db.scalars(select(Character).where(Character.novel_id == novel_id)))
    by_id = {c.id: c for c in characters}
    index = name_index(db, novel_id)
    def resolve(name):
        name = name.strip()
        if not name or name == 'Narrator': return name
        normalized = normalize_name(name)
        matches = index.get(normalized, set())
        if len(matches) > 1: raise HTTPException(409, f'Ambiguous character name: {name}; resolve aliases first')
        if matches: return by_id[next(iter(matches))].name
        used = {c.voice_id for c in characters} | {'en-us'}
        voice = next((v for v in VOICES if v not in used), [v for v in VOICES if v != 'en-us'][len(characters) % (len(VOICES) - 1)])
        character = Character(novel_id=novel_id, name=name, voice_id=voice, description='')
        db.add(character); db.flush()
        characters.append(character); by_id[character.id] = character; index[normalized] = {character.id}
        return character.name
    for scene in plan.scenes:
        scene.characters = list(dict.fromkeys(resolve(name) for name in scene.characters if name.strip()))
        for segment in scene.segments: segment.speaker = resolve(segment.speaker)

def persist_plan_revision(db, chapter, plan, expected_revision):
    if any(scene.chapter_id != chapter.id for scene in plan.scenes):
        raise HTTPException(400, 'Scene chapter ID mismatch')
    resolve_plan_characters(db, chapter.novel_id, plan)
    serialized = plan.model_dump_json()
    result = db.execute(update(Chapter).where(Chapter.id == chapter.id, Chapter.plan_revision == expected_revision)
                        .values(plan=serialized, status='review', plan_revision=Chapter.plan_revision + 1))
    if not result.rowcount:
        db.rollback(); raise HTTPException(409, 'The plan changed since it was opened; reload before saving')
    version = expected_revision + 1
    db.add(PlanRevision(chapter_id=chapter.id, version=version, plan_json=serialized))
    try: db.commit()
    except IntegrityError as exc:
        db.rollback(); raise HTTPException(409, 'The plan changed since it was opened; reload before saving') from exc
    return version

@app.get('/api/chapters/{chapter_id}/timeline')
def chapter_timeline(chapter_id: int):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
        return project_plan(Plan.model_validate_json(chapter.plan), chapter.plan_revision)

@app.get('/api/chapters/{chapter_id}/plan-revisions')
def list_plan_revisions(chapter_id: int):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        revisions = list(db.scalars(select(PlanRevision).where(PlanRevision.chapter_id == chapter_id).order_by(PlanRevision.version.desc())))
        return {'current_revision':chapter.plan_revision, 'plan':json.loads(normalized_plan_json(chapter.plan)) if chapter.plan else None,
                'revisions':[{'version':r.version, 'created_at':r.created_at, 'plan':json.loads(r.plan_json)} for r in revisions]}

@app.put('/api/chapters/{chapter_id}/plan-revisions')
def save_plan_revision(chapter_id: int, data: PlanRevisionWrite):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        version = persist_plan_revision(db, chapter, data.plan, data.expected_revision)
        return {'current_revision':version, 'plan':data.plan}

@app.post('/api/chapters/{chapter_id}/analyze')
def analyze_chapter(chapter_id: int):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id); novel = require(db, Novel, chapter.novel_id)
        try: plan = configured_director().analyze(chapter.id, chapter.text, novel.style, context_for_chapter(db, chapter))
        except Exception as exc: raise HTTPException(502, f'Director failed: {exc}')
        persist_plan_revision(db, chapter, plan, chapter.plan_revision)
        return plan
@app.put('/api/chapters/{chapter_id}/plan')
def save_plan(chapter_id: int, plan: Plan):
    with Session() as db:
        chapter = require(db, Chapter, chapter_id)
        persist_plan_revision(db, chapter, plan, chapter.plan_revision)
        return plan
@app.get('/api/novels/{novel_id}/character-suggestions')
def character_suggestions(novel_id: int, name: str = Query(min_length=1, max_length=200)):
    with Session() as db:
        require(db, Novel, novel_id)
        return suggest_characters(db, novel_id, name)

@app.get('/api/novels/{novel_id}/characters')
def characters(novel_id: int):
    with Session() as db:
        require(db, Novel, novel_id)
        rows = db.execute(select(Character, CharacterReference.image_asset_id).outerjoin(CharacterReference, CharacterReference.character_id == Character.id).where(Character.novel_id == novel_id))
        return [{**obj(character), 'reference_image_id': image_id} for character, image_id in rows]

@app.get('/api/characters/{character_id}/profile')
def character_profile(character_id: int):
    with Session() as db:
        require(db, Character, character_id)
        profile = db.get(CharacterProfile, character_id)
        aliases = list(db.scalars(select(CharacterAlias).where(CharacterAlias.character_id == character_id).order_by(CharacterAlias.id)))
        return {'profile': json.loads(profile.profile_json) if profile else {}, 'aliases': [obj(alias) for alias in aliases]}

@app.put('/api/characters/{character_id}/profile')
def update_character_profile(character_id: int, data: CharacterProfileWrite):
    with Session() as db:
        require(db, Character, character_id)
        profile = db.get(CharacterProfile, character_id)
        if not profile: profile = CharacterProfile(character_id=character_id); db.add(profile)
        profile.profile_json = data.model_dump_json(); db.commit()
        return data

@app.post('/api/characters/{character_id}/aliases', status_code=201)
def add_character_alias(character_id: int, data: CharacterAliasWrite):
    with Session() as db:
        character = require(db, Character, character_id)
        normalized = normalize_name(data.name)
        if len(normalized) > 200: raise HTTPException(422, 'Normalized alias is too long')
        if normalize_name('Narrator') == normalized: raise HTTPException(409, 'Narrator is reserved')
        if name_index(db, character.novel_id).get(normalized): raise HTTPException(409, 'This name or alias is already in use in this novel')
        alias = CharacterAlias(novel_id=character.novel_id, character_id=character_id, name=data.name, normalized=normalized)
        db.add(alias)
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'This alias is already in use in this novel') from exc
        return obj(alias)

@app.delete('/api/characters/{character_id}/aliases/{alias_id}', status_code=204)
def remove_character_alias(character_id: int, alias_id: int):
    from fastapi import Response
    with Session() as db:
        require(db, Character, character_id)
        alias = require(db, CharacterAlias, alias_id)
        if alias.character_id != character_id: raise HTTPException(404, 'Alias not found for this character')
        db.delete(alias); db.commit()
    return Response(status_code=204)

@app.get('/api/characters/{character_id}/references')
def list_character_references(character_id: int):
    with Session() as db:
        require(db, Character, character_id)
        return [obj(item) for item in db.scalars(select(CharacterReferenceItem).where(CharacterReferenceItem.character_id == character_id).order_by(CharacterReferenceItem.id))]

def save_reference_item(db, character, data, item=None):
    image = db.get(ImageAsset, data.image_asset_id)
    if not image or image.novel_id != character.novel_id:
        raise HTTPException(400, 'Choose an illustration from this novel')
    legacy = db.get(CharacterReference, character.id)
    if item is None:
        item = CharacterReferenceItem(character_id=character.id, image_asset_id=image.id)
        db.add(item)
    if item.id and legacy and legacy.image_asset_id == item.image_asset_id and (not data.approved or data.image_asset_id != item.image_asset_id):
        db.delete(legacy)
    for key, value in data.model_dump().items(): setattr(item, key, value)
    try: db.commit()
    except IntegrityError as exc:
        db.rollback(); raise HTTPException(409, 'This illustration is already in the character reference library') from exc
    return obj(item)

@app.post('/api/characters/{character_id}/references', status_code=201)
def add_character_reference_item(character_id: int, data: ReferenceItemWrite):
    with Session() as db:
        return save_reference_item(db, require(db, Character, character_id), data)

@app.put('/api/characters/{character_id}/references/{item_id}')
def update_character_reference_item(character_id: int, item_id: int, data: ReferenceItemWrite):
    with Session() as db:
        character = require(db, Character, character_id); item = require(db, CharacterReferenceItem, item_id)
        if item.character_id != character_id: raise HTTPException(404, 'Reference not found for this character')
        return save_reference_item(db, character, data, item)

@app.delete('/api/characters/{character_id}/references/{item_id}', status_code=204)
def delete_character_reference_item(character_id: int, item_id: int):
    from fastapi import Response
    with Session() as db:
        require(db, Character, character_id); item = require(db, CharacterReferenceItem, item_id)
        if item.character_id != character_id: raise HTTPException(404, 'Reference not found for this character')
        legacy = db.get(CharacterReference, character_id)
        if legacy and legacy.image_asset_id == item.image_asset_id: db.delete(legacy)
        db.delete(item); db.commit()
    return Response(status_code=204)

@app.put('/api/characters/{character_id}/reference')
def update_character_reference(character_id: int, data: CharacterReferenceUpdate):
    with Session() as db:
        character = require(db, Character, character_id)
        reference = db.get(CharacterReference, character_id)
        if data.image_asset_id is not None:
            image = db.get(ImageAsset, data.image_asset_id)
            if not image or image.novel_id != character.novel_id:
                raise HTTPException(400, 'Choose an illustration from this novel')
        old_id = reference.image_asset_id if reference else None
        if old_id is not None and old_id != data.image_asset_id:
            old_item = db.scalar(select(CharacterReferenceItem).where(CharacterReferenceItem.character_id == character_id, CharacterReferenceItem.image_asset_id == old_id))
            if old_item: old_item.approved = 0
        if data.image_asset_id is None:
            if reference: db.delete(reference)
        else:
            if reference: reference.image_asset_id = image.id
            else: db.add(CharacterReference(character_id=character.id, image_asset_id=image.id))
            item = db.scalar(select(CharacterReferenceItem).where(CharacterReferenceItem.character_id == character_id, CharacterReferenceItem.image_asset_id == image.id))
            if item: item.approved = 1
            else: db.add(CharacterReferenceItem(character_id=character_id, image_asset_id=image.id, label='Legacy reference', approved=1))
        db.commit()
        return {'character_id': character_id, 'reference_image_id': data.image_asset_id}

@app.put('/api/characters/{character_id}')
def update_character(character_id: int, data: CharacterUpdate):
    if data.voice_id not in VOICES: raise HTTPException(400, 'Unknown offline voice')
    with Session() as db:
        c = require(db, Character, character_id); c.description = data.description; c.voice_id = data.voice_id
        if data.speaking_rate is not None: c.speaking_rate = data.speaking_rate
        db.commit(); return obj(c)
@app.get('/api/characters/{character_id}/voice-preview')
def voice_preview(character_id: int):
    with Session() as db:
        character = require(db, Character, character_id)
        name, voice, rate = character.name, character.voice_id, character.speaking_rate
    content = f'I am {name}. This is a preview of my voice.'
    key = hashlib.sha256(('voice-preview-v2:' + voice + ':' + str(rate) + ':' + content).encode()).hexdigest()
    folder = ROOT / 'cache'; folder.mkdir(exist_ok=True)
    path = folder / (key + '.wav')
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=folder, suffix='.wav', delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            speech(content, voice, temp, speed=rate); temp.replace(path)
        except Exception as exc:
            temp.unlink(missing_ok=True)
            raise HTTPException(503, f'Voice preview failed: {exc}') from exc
    return FileResponse(path, filename='voice-preview.wav', media_type='audio/wav', content_disposition_type='inline')

@app.get('/api/voices')
def voices(): return VOICES
def generation_image_count(plan, regenerated: set[int] | None = None):
    regenerated = regenerated or set()
    return len({scene.visual_prompt for index, scene in enumerate(plan.scenes)
                if index not in regenerated and scene.image_asset_id is None}) + len(regenerated)

def estimate_for_chapter(db, chapter):
    if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
    try:
        settings = configured_image_settings()
        plan = Plan.model_validate_json(chapter.plan)
        if settings.provider in ('openai', 'runpod') and any(not scene.visual_prompt.strip() or len(scene.visual_prompt) > 8000 for scene in plan.scenes):
            raise ValueError('Paid image prompts must contain 1 to 8000 characters')
        count = generation_image_count(plan)
        total = count * settings.price_micros
        month_limit = configured_monthly_limit() if settings.provider in ('openai', 'runpod') else None
    except ValueError as exc:
        raise HTTPException(400, f'Invalid image configuration or plan: {exc}') from exc
    digest = hashlib.sha256((str(chapter.id) + ':' + plan.model_dump_json() + ':' + settings.model_dump_json() + ':' + str(month_limit)).encode()).hexdigest()
    current = monthly_reserved(db) if month_limit is not None else 0
    return settings, plan, {'provider':settings.provider, 'image_count':count, 'image_unit_micros':settings.price_micros,
        'estimated_max_micros':total, 'monthly_limit_micros':month_limit, 'monthly_reserved_micros':current,
        'confirmed_actual_micros':None, 'estimate_token':digest,
        'note':'Configured reservations are estimates, not provider-confirmed charges; verify rates and provider spending controls.'}

@app.get('/api/chapters/{chapter_id}/estimate')
def estimate_chapter(chapter_id: int):
    with Session() as db:
        return estimate_for_chapter(db, require(db, Chapter, chapter_id))[2]

@app.get('/api/usage')
def usage():
    with Session() as db:
        rows = list(db.scalars(select(UsageReservation).order_by(UsageReservation.id.desc()).limit(100)))
        return {'monthly_reserved_micros': monthly_reserved(db), 'confirmed_actual_micros': None,
                'reservations': [obj(row) for row in rows]}

def prepare_job(db, chapter: Chapter, data: JobCreate):
    if not chapter.plan: raise HTTPException(400, 'Analyze and review the plan first')
    if data.expected_plan_revision is not None and data.expected_plan_revision != chapter.plan_revision:
        raise HTTPException(409, 'The plan changed before the job was queued; reload and review it')
    if db.scalar(select(Job).where(Job.chapter_id == chapter.id, Job.status.in_(['queued','running']))): raise HTTPException(409, 'A job is already active for this chapter')
    settings, plan, estimate = estimate_for_chapter(db, chapter)
    regenerated = set(data.regenerate_images)
    scene_by_id = {scene.timeline_id: index for index, scene in enumerate(plan.scenes)}
    if any(scene_id not in scene_by_id for scene_id in data.regenerate_image_scene_ids):
        raise HTTPException(400, 'An image regeneration scene is not in the saved plan')
    regenerated.update(scene_by_id[scene_id] for scene_id in data.regenerate_image_scene_ids)
    if any(selection.scene >= len(plan.scenes) or selection.segment >= len(plan.scenes[selection.scene].segments) for selection in data.regenerate_speech):
        raise HTTPException(400, 'A speech regeneration selection is outside the saved plan')
    by_id = {segment.id: (si, index) for si, scene in enumerate(plan.scenes) for index, segment in enumerate(scene.segments)}
    if any(item_id not in by_id for item_id in data.regenerate_speech_ids):
        raise HTTPException(400, 'A speech regeneration item is not in the saved plan')
    selected = {(selection.scene, selection.segment) for selection in data.regenerate_speech}
    selected.update(by_id[item_id] for item_id in data.regenerate_speech_ids)
    speech_snapshot = [{'scene':si, 'segment':index, 'item_id':str(plan.scenes[si].segments[index].id)} for si, index in sorted(selected)]
    if any(index >= len(plan.scenes) for index in regenerated):
        raise HTTPException(400, 'An image regeneration selection is outside the saved plan')
    if settings.provider in ('openai', 'runpod') and regenerated:
        raise HTTPException(403, 'Paid image regeneration is unavailable')
    # Fresh variations have job-specific seeds and cannot be cached before the job exists.
    # For ordinary images, count only cache misses; the worker reserves each actual
    # attempt again, so deleting a cache entry after queueing cannot bypass the limit.
    uncached = {scene.visual_prompt for index, scene in enumerate(plan.scenes)
                if index not in regenerated and scene.image_asset_id is None
                and not (ROOT / 'cache' / (settings.cache_key(scene.visual_prompt) + '.png')).is_file()}
    image_count = len(uncached) + len(regenerated)
    if image_count > data.max_images:
        raise HTTPException(400, f'Plan requires up to {image_count} uncached image attempts; the approved limit is {data.max_images}')
    budget = dollars_to_micros(data.max_cost)
    if settings.provider in ('openai', 'runpod'):
        if not paid_generation_enabled():
            raise HTTPException(403, 'Paid image generation is disabled because a strict provider invoice cap cannot be guaranteed')
        if data.approved_estimate_token != estimate['estimate_token']:
            raise HTTPException(400, 'Review and approve the current cost estimate before starting paid generation')
        if budget < estimate['estimated_max_micros']:
            raise HTTPException(400, 'Episode limit is below the configured maximum estimate')
        if estimate['monthly_reserved_micros'] + estimate['estimated_max_micros'] > estimate['monthly_limit_micros']:
            raise HTTPException(400, 'Configured monthly reservation limit is too low for this estimate')
    elif budget != 0:
        raise HTTPException(400, 'Paid budgets are only supported when a paid provider is configured')
    novel = require(db, Novel, chapter.novel_id)
    cue_ids = {cue.asset_id for scene in plan.scenes for cue in scene.sound_cues}
    sounds = list(db.scalars(select(SoundAsset).where(SoundAsset.novel_id == novel.id, SoundAsset.id.in_(cue_ids)))) if cue_ids else []
    if {sound.id for sound in sounds} != cue_ids:
        raise HTTPException(400, 'A sound cue references an unavailable sound in this novel')
    sound_snapshot = {str(sound.id): sound.path for sound in sounds}
    sounds_by_id = {sound.id: sound for sound in sounds}
    cues_by_id = {cue.id: cue for scene in plan.scenes for cue in scene.sound_cues}
    regenerated_sounds = {}
    for cue_id in data.regenerate_sound_ids:
        cue = cues_by_id.get(cue_id)
        if not cue: raise HTTPException(400, 'A selected sound cue is not in the saved plan')
        sound = sounds_by_id[cue.asset_id]
        if sound.source_type != 'procedural' or not sound.generation_json:
            raise HTTPException(400, 'Only locally synthesized sounds can be regenerated')
        try:
            recipe = json.loads(sound.generation_json)
            if recipe.get('algorithm') not in ('procedural-v1', 'procedural-v2'): raise ValueError('Unsupported algorithm')
            validated = SyntheticSoundCreate(name='Sound', kind=recipe['kind'], duration=recipe['duration'], seed=recipe['seed'])
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(400, 'The selected synthesized sound has invalid generation settings') from exc
        regenerated_sounds[str(cue_id)] = {**validated.model_dump(exclude={'name'}), 'algorithm':'procedural-v2'}
    image_ids = {scene.image_asset_id for index, scene in enumerate(plan.scenes) if scene.image_asset_id is not None and index not in regenerated}
    images = list(db.scalars(select(ImageAsset).where(ImageAsset.novel_id == novel.id, ImageAsset.id.in_(image_ids)))) if image_ids else []
    if {image.id for image in images} != image_ids:
        raise HTTPException(400, 'A scene references an unavailable illustration in this novel')
    image_assets_snapshot = {str(image.id): image.path for image in images}
    characters = list(db.scalars(select(Character).where(Character.novel_id == chapter.novel_id)))
    voices = {c.name: c.voice_id for c in characters}
    rates = {c.name: c.speaking_rate for c in characters}
    job = Job(chapter_id=chapter.id, plan_snapshot=plan.model_dump_json(), voices_snapshot=json.dumps(voices),
              voice_rates_snapshot=json.dumps(rates),
              image_config=settings.model_dump_json(), max_images=data.max_images,
              regenerate_images=json.dumps(sorted(regenerated)),
              regenerate_speech=json.dumps(speech_snapshot),
              sound_snapshot=json.dumps(sound_snapshot),
              regenerated_sounds=json.dumps(regenerated_sounds),
              image_assets_snapshot=json.dumps(image_assets_snapshot),
              resolution=data.resolution, render_quality=data.render_quality, embed_subtitles=data.embed_subtitles, normalize_audio=data.normalize_audio, aspect_ratio=data.aspect_ratio, music_path=novel.music_path, music_volume=data.music_volume, ducking_ratio=data.ducking_ratio, narrator_volume=data.narrator_volume,
              max_cost_micros=budget, monthly_limit_micros=estimate['monthly_limit_micros'] or 0, estimate_micros=estimate['estimated_max_micros'])
    chapter.status='queued'; db.add(job)
    return job

@app.post('/api/chapters/{chapter_id}/jobs', status_code=202)
def start_job(chapter_id: int, data: JobCreate):
    with Session() as db:
        job = prepare_job(db, require(db, Chapter, chapter_id), data)
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'A job is already active for this chapter') from exc
        return obj(job)

@app.post('/api/novels/{novel_id}/batch-jobs', status_code=202)
def start_batch(novel_id: int, data: BatchJobCreate):
    with Session() as db:
        require(db, Novel, novel_id)
        try: settings = configured_image_settings()
        except ValueError as exc: raise HTTPException(400, f'Invalid image configuration: {exc}') from exc
        if settings.provider in ('openai', 'runpod'):
            raise HTTPException(403, 'Batch paid generation is unavailable')
        pending = []
        try:
            for chapter_id in data.chapter_ids:
                chapter = require(db, Chapter, chapter_id)
                if chapter.novel_id != novel_id: raise HTTPException(404, 'Chapter not found in this novel')
                pending.append(prepare_job(db, chapter, data))
            db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'A chapter already has an active job; no jobs were queued') from exc
        return [obj(job) for job in pending]

@app.get('/api/summary')
def summary():
    with Session() as db:
        return {'completed_episodes': db.scalar(select(func.count(Job.id)).where(Job.status == 'completed')) or 0,
                'active_jobs': db.scalar(select(func.count(Job.id)).where(Job.status.in_(['queued', 'running']))) or 0}

@app.get('/api/jobs')
def jobs():
    with Session() as db: return [obj(x) for x in db.scalars(select(Job).order_by(Job.id.desc()).limit(100))]
@app.get('/api/chapters/{chapter_id}/jobs')
def chapter_jobs(chapter_id: int):
    with Session() as db:
        require(db, Chapter, chapter_id)
        return [obj(job) for job in db.scalars(select(Job).where(Job.chapter_id == chapter_id).order_by(Job.id.desc()).limit(100))]

@app.get('/api/jobs/{job_id}')
def get_job(job_id: int):
    with Session() as db: return obj(require(db, Job, job_id))
@app.post('/api/jobs/{job_id}/cancel')
def cancel(job_id: int):
    with Session() as db:
        job = require(db, Job, job_id)
        # The worker may claim a queued job between the read and this write.
        # Conditional updates ensure that case requests cancellation of the
        # running job instead of silently changing its status underneath it.
        queued = db.execute(update(Job).where(Job.id == job_id, Job.status == 'queued')
                            .values(status='cancelled', stage='cancelled'))
        if queued.rowcount:
            chapter = db.get(Chapter, job.chapter_id)
            if matches_plan(job, chapter): chapter.status = 'cancelled'
        else:
            running = db.execute(update(Job).where(Job.id == job_id, Job.status == 'running')
                                 .values(cancel_requested=1))
            if not running.rowcount: raise HTTPException(409, 'Job is not active')
        db.commit(); db.refresh(job); return obj(job)
@app.post('/api/jobs/{job_id}/retry')
def retry(job_id: int, data: RetryRequest | None = None):
    with Session() as db:
        job = require(db, Job, job_id)
        if job.status not in ('failed', 'cancelled'): raise HTTPException(409, 'Only failed or cancelled jobs can be retried')
        if db.scalar(select(Job.id).where(Job.chapter_id == job.chapter_id, Job.id != job.id, Job.status.in_(['queued','running']))):
            raise HTTPException(409, 'Another job is active for this chapter')
        if data and data.max_images is not None:
            if data.max_images < job.images_attempted:
                raise HTTPException(400, 'The limit cannot be lower than the number of image attempts already reserved')
            job.max_images = data.max_images
        job.status='queued'; job.stage='queued'; job.progress=0; job.error=None; job.cancel_requested=0
        chapter = db.get(Chapter, job.chapter_id)
        if matches_plan(job, chapter): chapter.status = 'queued'
        try: db.commit()
        except IntegrityError as exc:
            db.rollback(); raise HTTPException(409, 'Another job is active for this chapter') from exc
        return obj(job)
@app.get('/api/jobs/{job_id}/files/{kind}')
def file(job_id: int, kind: str):
    if kind not in ('mp4','mp3','srt'): raise HTTPException(404, 'Unknown export')
    with Session() as db:
        job = require(db, Job, job_id)
        if job.status != 'completed': raise HTTPException(409, 'Episode is not complete')
    path = ROOT / 'episodes' / str(job_id) / ('episode.' + kind)
    if not path.is_file(): raise HTTPException(404, 'Export not found')
    return FileResponse(path, filename=path.name, media_type={'mp4':'video/mp4','mp3':'audio/mpeg','srt':'application/x-subrip'}[kind], content_disposition_type='inline' if kind == 'mp4' else 'attachment')

@app.get('/api/jobs/{job_id}/timeline')
def job_timeline(job_id: int):
    with Session() as db:
        job = require(db, Job, job_id)
        if job.status != 'completed': raise HTTPException(409, 'Episode is not complete')
    path = ROOT / 'episodes' / str(job_id) / 'timeline.json'
    if not path.is_file(): raise HTTPException(404, 'Timing data is unavailable for this older episode')
    try: return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc: raise HTTPException(500, 'Episode timing data is unreadable') from exc

@app.get('/api/jobs/{job_id}/scenes')
def job_scenes(job_id: int):
    with Session() as db:
        job = require(db, Job, job_id)
        if job.status != 'completed': raise HTTPException(409, 'Episode is not complete')
        chapter = require(db, Chapter, job.chapter_id)
        plan = Plan.model_validate_json(job.plan_snapshot or chapter.plan)
        return [{'index': index, 'id': scene.id, 'description': scene.description,
                 'available': (ROOT / 'episodes' / str(job_id) / f'scene-{index:04}.mp4').is_file()}
                for index, scene in enumerate(plan.scenes)]

@app.get('/api/jobs/{job_id}/scenes/{index}/preview')
def scene_preview(job_id: int, index: int):
    if index < 0: raise HTTPException(404, 'Scene not found')
    scenes = job_scenes(job_id)
    if index >= len(scenes) or not scenes[index]['available']: raise HTTPException(404, 'Scene preview not found')
    path = ROOT / 'episodes' / str(job_id) / f'scene-{index:04}.mp4'
    return FileResponse(path, filename=f'scene-{index+1}.mp4', media_type='video/mp4', content_disposition_type='inline')
@app.websocket('/api/ws/jobs/{job_id}')
async def job_socket(ws: WebSocket, job_id: int):
    await ws.accept(); last = None
    try:
        while True:
            with Session() as db:
                job = db.get(Job, job_id); state = obj(job) if job else {'error':'Job not found'}
            data = json.dumps(state, default=str)
            if data != last: await ws.send_text(data); last = data
            if not job or state['status'] in ('completed','failed','cancelled'): break
            await asyncio.sleep(1)
    except (WebSocketDisconnect, OSError, RuntimeError): pass
    finally:
        # The client or server may already have closed the connection during shutdown.
        with suppress(WebSocketDisconnect, OSError, RuntimeError):
            await ws.close()
