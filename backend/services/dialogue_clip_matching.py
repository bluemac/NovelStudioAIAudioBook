"""Find timestamped transcript passages matching explicitly attributed dialogue.

A script character is not necessarily the recorded speaker (e.g. an audiobook
narrator). These are suggestions for listening, not verified speaker identities.
"""
import re
from collections import defaultdict

WORD=re.compile(r"[^\W_]+(?:['’][^\W_]+)?",re.UNICODE)

def words(value):return [m.group().casefold().replace('’',"'") for m in WORD.finditer(value)]

def find_dialogue_clips(timings,dialogue):
    # Bound memory and CPU even when processing unusually long recordings.
    tokens=[];starts=[];ends=[]
    for row in timings[:10000]:
        if not isinstance(row,dict) or not isinstance(row.get('text'),str):continue
        start,end=row.get('start'),row.get('end')
        if isinstance(start,bool) or isinstance(end,bool) or not isinstance(start,(float,int)) or not isinstance(end,(float,int)) or not 0<=start<end<=86400:continue
        for token in words(row['text']):
            tokens.append(token);starts.append(float(start));ends.append(float(end))
            if len(tokens)>=100000:break
        if len(tokens)>=100000:break
    index=defaultdict(list)
    for i in range(max(0,len(tokens)-3)):index[tuple(tokens[i:i+4])].append(i)
    # A phrase attributed to multiple characters cannot identify a speaker.
    phrases=[];owners=defaultdict(set)
    for item in dialogue[:2000]:
        phrase=words(item['text'])[:60]
        if len(phrase)<5:continue
        key=tuple(phrase);owners[key].add(item['character_id']);phrases.append((item,key))
    results={}
    for item,phrase in phrases:
        character_id=item['character_id']
        if len(owners[phrase])!=1:continue
        hits=[]
        for i in index.get(phrase[:4],[])[:100]:
            j=i+len(phrase)
            if j<=len(tokens) and tuple(tokens[i:j])==phrase and 0<ends[j-1]-starts[i]<=60:
                hits.append((starts[i],ends[j-1]))
        # Repeated matching passages are ambiguous; do not guess which one.
        unique=list(dict.fromkeys(hits))
        if len(unique)!=1:continue
        start,end=unique[0];candidate={'start':start,'end':end,'dialogue':item['text'][:500],'word_count':len(phrase)}
        if character_id not in results or candidate['word_count']>results[character_id]['word_count']:results[character_id]=candidate
    # Overlapping intervals cannot safely identify different speakers at this
    # transcription granularity (both may simply be read by a narrator).
    ambiguous=set()
    entries=list(results.items())
    for i,(first_id,first) in enumerate(entries):
        for second_id,second in entries[i+1:]:
            if first['start']<second['end'] and second['start']<first['end']:
                ambiguous.update((first_id,second_id))
    return {key:value for key,value in results.items() if key not in ambiguous}
