"""Retrieve bounded, chapter-indexed user-authored continuity facts."""
import hashlib
import json
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import aliased
from ...models import StoryFact, OverlapDecision

MAX_CONTEXT_FACTS = 12
MAX_FACT_CHARS = 400

def context_for_chapter(db, chapter):
    # Subject matches outrank recency. The chapter text is used only for local
    # ranking and is not stored in or returned with the continuity records.
    subject_in_text = func.instr(func.lower(chapter.text), func.lower(StoryFact.subject)) > 0
    query = (select(StoryFact).where(StoryFact.novel_id == chapter.novel_id,
             StoryFact.start_chapter <= chapter.number,
             or_(StoryFact.end_chapter.is_(None), StoryFact.end_chapter >= chapter.number))
             .order_by(case((subject_in_text, 1), else_=0).desc(), StoryFact.start_chapter.desc(), StoryFact.id.desc())
             .limit(MAX_CONTEXT_FACTS))
    return [{'category': fact.category, 'subject': fact.subject,
             'content': fact.content[:MAX_FACT_CHARS], 'start_chapter':fact.start_chapter,
             'end_chapter':fact.end_chapter} for fact in db.scalars(query)]


def pair_signature(first, second):
    fields = lambda f: [f.id, f.subject, f.category, f.content, f.start_chapter, f.end_chapter]
    return hashlib.sha256(json.dumps([fields(first), fields(second)], ensure_ascii=False).encode()).hexdigest()


def possible_overlaps(db, novel_id, limit=100):
    """Find potentially conflicting records without claiming semantic contradiction."""
    left, right = aliased(StoryFact), aliased(StoryFact)
    query = (select(left, right).join(right, and_(
        left.novel_id == right.novel_id, left.id < right.id,
        left.category == right.category,
        func.lower(func.trim(left.subject)) == func.lower(func.trim(right.subject)),
        func.lower(func.trim(left.content)) != func.lower(func.trim(right.content)),
        or_(left.end_chapter.is_(None), left.end_chapter >= right.start_chapter),
        or_(right.end_chapter.is_(None), right.end_chapter >= left.start_chapter)))
        .where(left.novel_id == novel_id)
        .order_by(left.id.desc(), right.id.desc()))
    decisions = {(d.first_id, d.second_id): d.signature for d in db.scalars(
        select(OverlapDecision).where(OverlapDecision.novel_id == novel_id))}
    rows = []
    for first, second in db.execute(query).yield_per(200):
        if decisions.get((first.id, second.id)) == pair_signature(first, second): continue
        rows.append((first, second))
        if len(rows) > limit: break
    def record(fact):
        return {'id': fact.id, 'subject': fact.subject, 'category': fact.category,
                'content': fact.content, 'start_chapter': fact.start_chapter, 'end_chapter': fact.end_chapter}
    return {'pairs': [{'first': record(first), 'second': record(second)} for first, second in rows[:limit]],
            'truncated': len(rows) > limit}
