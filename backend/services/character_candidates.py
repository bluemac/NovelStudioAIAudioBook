"""Reviewable name candidates from transcribed prose, without external calls."""
import re
from collections import defaultdict

# Sentence-leading common words are not useful character candidates. This is a
# heuristic, not entity recognition; all candidates require user review.
_STOP = frozenset('a an and as at but by for from he her his i if in into it its let my no not of on once or our she so than that the their them then there these they this those three to two up us was we when where while who with you your after again all almost already also although another anyone anything arena battle beast beasts before beginning big bronze combat competition day everyone everything group however how unlike now one only other place prepare record team three time until victory what why unlike yes'.split())
_NAME = re.compile(r"(?<![\w’'-])[^\W\d_][\w’'-]{1,59}", re.UNICODE)


def extract_candidates(source: str):
    counts = defaultdict(lambda: {'name':'', 'count':0, 'inside':0, 'example':''})
    for match in _NAME.finditer(source):
        name=match.group()
        if name.endswith(("'s", '’s')):name=name[:-2]
        if not name[0].isupper() or not name[1:].islower() or name.casefold() in _STOP:
            continue
        # Ignore sentence-initial capitalization unless the same name also
        # appears inside a sentence, where it is less likely to be a common word.
        before=match.start()-1
        while before>=0 and source[before] in ' \t\r':before-=1
        inside=bool(before>=0 and source[before] not in '.!?\n')
        key=name.casefold(); item=counts[key]
        item['name']=name;item['count']+=1;item['inside']+=inside
        if not item['example']:
            start=max(source.rfind('\n',0,match.start()),source.rfind('.',0,match.start()),0)
            end=source.find('\n',match.end())
            if end<0:end=len(source)
            item['example']=source[start:end].strip()[:220]
    return sorted(({'name':v['name'],'mentions':v['count'],'example':v['example']} for v in counts.values()
                   if v['count']>=2 and v['inside']>=1),key=lambda v:(-v['mentions'],v['name'].casefold()))[:100]
