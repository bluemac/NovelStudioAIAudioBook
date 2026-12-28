"""Retrieve bounded, chapter-indexed user-authored continuity facts."""
import hashlib
import json
import re
from itertools import islice
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import aliased
from ...models import StoryFact, OverlapDecision, StoryFactEntity, StoryEntity, CharacterAlias, ContinuityProposal, Chapter
from ...text_normalization import normalize_name

MAX_CONTEXT_FACTS = 12
MAX_FACT_CHARS = 400

def matching_text(value: str) -> str:
    return normalize_name(value)

def mentions_subject(text: str, subject: str) -> bool:
    """Match a complete name or phrase without treating word fragments as names."""
    subject = matching_text(subject)
    if not subject: return False
    return _mentions_folded_subject(matching_text(text), subject)


def _mentions_folded_subject(text: str, subject: str) -> bool:
    if subject not in text: return False
    return re.search(r'(?<!\w)' + re.escape(subject) + r'(?!\w)', text) is not None


def context_for_chapter(db, chapter, include_autopilot_proposals=False):
    # Process active facts in recency order. Select complete subject matches
    # first, then fill remaining slots with recent facts. Stream rows so a
    # large story memory does not need to be loaded into application memory.
    text = matching_text(chapter.text)
    # Reviewed entity links allow a fact recorded under one name to be found
    # when the source chapter uses another. Future and undated aliases must
    # never influence an earlier chapter's context.
    mentioned_names = {}
    entities = select(StoryEntity.id, StoryEntity.name).where(
        StoryEntity.novel_id == chapter.novel_id, StoryEntity.known_from <= chapter.number)
    for entity_id, name in db.execute(entities).yield_per(200):
        subject=matching_text(name)
        if subject and _mentions_folded_subject(text,subject): mentioned_names.setdefault(subject,set()).add(entity_id)
    aliases = (select(StoryEntity.id, CharacterAlias.name)
        .join(CharacterAlias, CharacterAlias.character_id == StoryEntity.character_id)
        .where(StoryEntity.novel_id == chapter.novel_id, StoryEntity.known_from <= chapter.number,
               CharacterAlias.novel_id == chapter.novel_id, CharacterAlias.known_from.is_not(None),
               CharacterAlias.known_from <= chapter.number))
    for entity_id, name in db.execute(aliases).yield_per(200):
        subject=matching_text(name)
        if subject and _mentions_folded_subject(text,subject): mentioned_names.setdefault(subject,set()).add(entity_id)
    # A name shared by multiple chapter-known entities cannot identify any one
    # of them. Keep their facts eligible as recent context, but do not promote
    # them on the basis of that ambiguous name alone.
    mentioned_entities = {next(iter(ids)) for ids in mentioned_names.values() if len(ids)==1}
    query = (select(StoryFact).where(StoryFact.novel_id == chapter.novel_id,
             StoryFact.start_chapter <= chapter.number,
             or_(StoryFact.end_chapter.is_(None), StoryFact.end_chapter >= chapter.number))
             .order_by(StoryFact.start_chapter.desc(), StoryFact.id.desc()))
    mentioned, recent = [], []
    facts = iter(db.scalars(query).yield_per(200))
    while batch := list(islice(facts, 200)):
        linked = set()
        if mentioned_entities:
            links = select(StoryFactEntity.fact_id, StoryFactEntity.entity_id).where(
                StoryFactEntity.fact_id.in_([fact.id for fact in batch]))
            linked = {fact_id for fact_id, entity_id in db.execute(links) if entity_id in mentioned_entities}
        for fact in batch:
            subject = matching_text(fact.subject)
            if fact.id in linked or (subject and _mentions_folded_subject(text, subject)):
                mentioned.append(fact)
                if len(mentioned) == MAX_CONTEXT_FACTS: break
            elif len(recent) < MAX_CONTEXT_FACTS:
                recent.append(fact)
        if len(mentioned) == MAX_CONTEXT_FACTS: break
    selected = (mentioned + recent)[:MAX_CONTEXT_FACTS]
    result=[{'category': fact.category, 'subject': fact.subject,
             'content': fact.content[:MAX_FACT_CHARS], 'start_chapter':fact.start_chapter,
             'end_chapter':fact.end_chapter} for fact in selected]
    if include_autopilot_proposals and len(result)<MAX_CONTEXT_FACTS:
        # Suggestions remain pending and are explicitly labeled. Only validated
        # source spans from earlier chapters are eligible; never leak the future.
        from .extraction import ProposedFact, Proposals, validate_sources
        query=(select(ContinuityProposal,Chapter).join(Chapter,Chapter.id==ContinuityProposal.chapter_id)
            .where(Chapter.novel_id==chapter.novel_id,Chapter.number<chapter.number,ContinuityProposal.status=='pending')
            .order_by(Chapter.number.desc(),ContinuityProposal.id.desc()).limit(200))
        relevant=[];recent=[]
        for proposal,source in db.execute(query):
            try:
                fact=ProposedFact.model_validate_json(proposal.data_json)
                validate_sources(Proposals(facts=[fact]),source)
            except (ValueError,TypeError): continue
            if fact.start_chapter>chapter.number or (fact.end_chapter is not None and fact.end_chapter<chapter.number): continue
            item={'category':fact.category,'subject':fact.subject,'content':'[Unreviewed earlier-chapter suggestion] '+fact.content[:MAX_FACT_CHARS-38],'start_chapter':fact.start_chapter,'end_chapter':fact.end_chapter}
            (relevant if mentions_subject(chapter.text,fact.subject) else recent).append(item)
        result.extend((relevant+recent)[:MAX_CONTEXT_FACTS-len(result)])
    return result


def pair_signature(first, second, db=None):
    fields = lambda f: [f.id, f.subject, f.category, f.content, f.start_chapter, f.end_chapter]
    values = [fields(first), fields(second)]
    if db is not None:
        links = list(db.execute(select(StoryFactEntity.fact_id, StoryFactEntity.entity_id)
                                .where(StoryFactEntity.fact_id.in_([first.id, second.id]))
                                .order_by(StoryFactEntity.fact_id, StoryFactEntity.entity_id)))
        if links: values.append([list(link) for link in links])
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def possible_overlaps(db, novel_id, limit=100):
    """Find potentially conflicting records without claiming semantic contradiction."""
    left, right = aliased(StoryFact), aliased(StoryFact)
    first_link, second_link = aliased(StoryFactEntity), aliased(StoryFactEntity)
    same_entity = (select(first_link.id).join(second_link, first_link.entity_id == second_link.entity_id)
                   .where(first_link.fact_id == left.id, second_link.fact_id == right.id).exists())
    query = (select(left, right).join(right, and_(
        left.novel_id == right.novel_id, left.id < right.id,
        left.category == right.category,
        or_(left.normalized_subject == right.normalized_subject, same_entity),
        left.normalized_content != right.normalized_content,
        or_(left.end_chapter.is_(None), left.end_chapter >= right.start_chapter),
        or_(right.end_chapter.is_(None), right.end_chapter >= left.start_chapter)))
        .where(left.novel_id == novel_id)
        .order_by(left.id.desc(), right.id.desc()))
    decisions = {(d.first_id, d.second_id): d for d in db.scalars(
        select(OverlapDecision).where(OverlapDecision.novel_id == novel_id))}
    rows = []
    for first, second in db.execute(query).yield_per(200):
        decision = decisions.get((first.id, second.id))
        if decision and decision.decision != 'reopened' and decision.signature == pair_signature(first, second, db): continue
        rows.append((first, second))
        if len(rows) > limit: break
    def record(fact):
        return {'id': fact.id, 'subject': fact.subject, 'category': fact.category,
                'content': fact.content, 'start_chapter': fact.start_chapter, 'end_chapter': fact.end_chapter,
                'revision': fact.revision}
    def review_version(first, second):
        decision = decisions.get((first.id, second.id))
        return f'{decision.id}:{decision.revision}' if decision else 'none'
    return {'pairs': [{'first': record(first), 'second': record(second), 'signature': pair_signature(first, second, db),
                       'review_version': review_version(first, second)} for first, second in rows[:limit]],
            'truncated': len(rows) > limit}


def reference_appearance_context(db, character):
    """Return source-checked suggestions known when a character first appears."""
    from ...schemas import Plan
    from .extraction import ProposedFact, Proposals, validate_sources
    chapters=list(db.scalars(select(Chapter).where(Chapter.novel_id==character.novel_id).order_by(Chapter.number)))
    first=None
    for chapter in chapters:
        if not chapter.plan: continue
        try: plan=Plan.model_validate_json(chapter.plan)
        except ValueError: continue
        if any(any(matching_text(n)==matching_text(character.name) for n in scene.characters) or
               any(matching_text(segment.speaker)==matching_text(character.name) for segment in scene.segments)
               for scene in plan.scenes):
            first=chapter.number;break
    if first is None:return ''
    rows=db.execute(select(ContinuityProposal,Chapter).join(Chapter,Chapter.id==ContinuityProposal.chapter_id)
        .where(Chapter.novel_id==character.novel_id,Chapter.number<=first,ContinuityProposal.status=='pending')
        .order_by(Chapter.number,ContinuityProposal.id).limit(200))
    details=[]
    for proposal,source in rows:
        try:
            fact=ProposedFact.model_validate_json(proposal.data_json)
            validate_sources(Proposals(facts=[fact]),source)
        except (ValueError,TypeError):continue
        if (fact.category in ('appearance','clothing') and matching_text(fact.subject)==matching_text(character.name)
            and fact.start_chapter<=first and (fact.end_chapter is None or fact.end_chapter>=first)):
            details.append(fact.content[:200])
            if len(details)>=4:break
    return '; '.join(details)[:600]
