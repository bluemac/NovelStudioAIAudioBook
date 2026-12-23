"""Deterministic, novel-scoped character name resolution."""
from collections import defaultdict
from sqlalchemy import select
from ..models import Character, CharacterAlias
from ..text_normalization import normalize_name


def name_index(db, novel_id: int, chapter: int | None = None):
    index = defaultdict(set)
    for character in db.scalars(select(Character).where(Character.novel_id == novel_id)):
        index[normalize_name(character.name)].add(character.id)
    aliases = select(CharacterAlias).where(CharacterAlias.novel_id == novel_id)
    if chapter is not None: aliases = aliases.where(CharacterAlias.known_from.is_not(None), CharacterAlias.known_from <= chapter)
    for alias in db.scalars(aliases):
        index[alias.normalized].add(alias.character_id)
    return index


def suggest_characters(db, novel_id: int, value: str, limit: int = 5):
    """Suggest, but never merge, character names and aliases for human review."""
    from difflib import SequenceMatcher
    query = normalize_name(value)
    if not query: return []
    characters = list(db.scalars(select(Character).where(Character.novel_id == novel_id)))
    aliases = list(db.scalars(select(CharacterAlias).where(CharacterAlias.novel_id == novel_id)))
    names = {character.id: [character.name] for character in characters}
    for alias in aliases:
        if alias.character_id in names: names[alias.character_id].append(alias.name)
    results = []
    for character in characters:
        scored = [(SequenceMatcher(None, query, normalize_name(name), autojunk=False).ratio(), name)
                  for name in names[character.id]]
        score, matched = max(scored, key=lambda entry: entry[0])
        if score >= .65: results.append({'id':character.id, 'name':character.name, 'matched':matched, 'score':round(score, 3)})
    return sorted(results, key=lambda item: (-item['score'], item['name'].casefold(), item['id']))[:limit]


def suggest_story_entities(db, novel_id: int, value: str, chapter: int, limit: int = 10):
    """Chapter-valid, review-only suggestions. Undated aliases are excluded."""
    from difflib import SequenceMatcher
    from ..models import StoryEntity
    query=normalize_name(value)
    if not query: return []
    entities=list(db.scalars(select(StoryEntity).where(StoryEntity.novel_id==novel_id,StoryEntity.known_from<=chapter)))
    aliases=list(db.scalars(select(CharacterAlias).where(CharacterAlias.novel_id==novel_id, CharacterAlias.known_from.is_not(None), CharacterAlias.known_from<=chapter)))
    results=[]
    for entity in entities:
        names=[(entity.name,'name')]+[(a.name,'alias') for a in aliases if entity.character_id is not None and a.character_id==entity.character_id]
        scored=[(SequenceMatcher(None,query,normalize_name(name),autojunk=False).ratio(),name,kind) for name,kind in names]
        score,matched,kind=max(scored,key=lambda item:(item[0],item[2]=='name',item[1]))
        if score>=.65: results.append({'id':entity.id,'name':entity.name,'category':entity.category,'known_from':entity.known_from,'matched':matched,'match_type':kind,'score':round(score,3)})
    results.sort(key=lambda item:(-item['score'],normalize_name(item['name']),item['id']))
    for item in results: item['ambiguous']=sum(other['score']==item['score'] for other in results)>1
    return results[:limit]
