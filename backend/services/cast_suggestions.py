"""Best-effort cast labels based on matched script text, not voice identity."""
from collections import Counter
from .dialogue_clip_matching import words

ANCHOR_WORDS=5
MAX_WORDS=150000


def suggest_cast_groups(groups,script_segments):
    # Index only exact word sequences whose role is unambiguous across the
    # saved plans. A text match cannot prove who performed the words.
    owners={};indexed=0
    for item in script_segments:
        role=item['role'];tokens=words(item['text'])
        for pos in range(max(0,len(tokens)-ANCHOR_WORDS+1)):
            anchor=tuple(tokens[pos:pos+ANCHOR_WORDS]);previous=owners.get(anchor,'missing')
            if previous=='missing':owners[anchor]=role
            elif previous!=role:owners[anchor]=None
            indexed+=1
            if indexed>=MAX_WORDS:break
        if indexed>=MAX_WORDS:break
    result={}
    for group in groups:
        votes=Counter()
        for segment in group.get('segments',[]):
            tokens=words(segment.get('text',''));evidence=Counter()
            for pos in range(max(0,len(tokens)-ANCHOR_WORDS+1)):
                role=owners.get(tuple(tokens[pos:pos+ANCHOR_WORDS]))
                if role is not None:evidence[role]+=1
            ranked=evidence.most_common(2)
            if ranked and (len(ranked)==1 or ranked[0][1]>=2*ranked[1][1]):votes[ranked[0][0]]+=1
        ranked=votes.most_common(2)
        if ranked and (len(ranked)==1 or ranked[0][1]>=2*ranked[1][1]):result[str(group['id'])]=ranked[0][0]
    return result
