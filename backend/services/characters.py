"""Deterministic, novel-scoped character name resolution."""
import unicodedata
from collections import defaultdict
from sqlalchemy import select
from ..models import Character, CharacterAlias


def normalize_name(value: str) -> str:
    return ' '.join(unicodedata.normalize('NFKC', value).split()).casefold()


def name_index(db, novel_id: int):
    index = defaultdict(set)
    for character in db.scalars(select(Character).where(Character.novel_id == novel_id)):
        index[normalize_name(character.name)].add(character.id)
    for alias in db.scalars(select(CharacterAlias).where(CharacterAlias.novel_id == novel_id)):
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
