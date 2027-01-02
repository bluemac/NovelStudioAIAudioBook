"""Convert source-grounded director beats into approximate, editable takes."""
from .animation_planning import scene_seconds
from ..schemas import AnimationTake


def apply_motion_beats(scene, beats):
    """Accept only unique excerpts in the preserved speech; never rewrite it."""
    if scene.animation_takes or scene.animation_candidate_id is not None:
        return
    total=sum(len(s.text) for s in scene.segments)
    if not total:
        return
    duration=min(3600.0,max(0.1,scene_seconds(scene)))
    candidates=[]
    cursor=0
    for segment in scene.segments:
        for beat in beats:
            excerpt=beat.excerpt
            if excerpt and sum(s.text.count(excerpt) for s in scene.segments)==1 and segment.text.count(excerpt)==1:
                at=segment.text.find(excerpt)
                candidates.append((cursor+at,segment,at/max(1,len(segment.text)),beat))
        cursor+=len(segment.text)
    candidates.sort(key=lambda item:item[0])
    chosen=[]
    for position,segment,fraction,beat in candidates:
        start=min(max(0.0,duration-0.001),round(duration*position/total,3))
        if chosen and start<=chosen[-1][0]:
            continue
        chosen.append((start,segment,fraction,beat))
    if not chosen:
        return
    takes=[]
    if chosen[0][0]>0:
        takes.append(AnimationTake(start=0,end=chosen[0][0],motion_prompt=(
            'Hold the established composition with restrained, natural movement; '
            'preserve identities and lighting until the narrated action begins.')))
    for index,(start,segment,fraction,beat) in enumerate(chosen):
        end=chosen[index+1][0] if index+1<len(chosen) else max(duration,start+0.001)
        if end<=start:
            continue
        takes.append(AnimationTake(start=start,end=end,motion_prompt=beat.motion_prompt,
            anchor_segment_id=segment.id,anchor_fraction=fraction,
            continuity='Timing is estimated from position in the spoken segment; later clips continue from the previous ending frame when supported and usable.'))
    scene.animation_takes=takes


def action_pattern():
    import re
    return re.compile(r'\b(?:opens?|opened|opening|roars?|roared|roaring|draws?|drew|drawing|jumps?|jumped|jumping|leaps?|leapt|leaping|'
        r'attacks?|attacked|strikes?|struck|falls?|fell|casts?|cast|releases?|released|'
        r'turns?|turned|runs?|ran|lands?|landed|charges?|charged|crouch(?:es|ed)?|tens(?:es|ed)|inhales?|inhaled|lifts?|lifted|braces?|braced|settles?|settled|fuses?|fused|fusing|emits?|emitted|emitting|impacts?|impacted|impacting|paraly[sz](?:es|ed|ing)|spins?|spun|spinning|transforms?|transformed|transforming)\b',re.I)


def opening_setup(text):
    import re
    match=action_pattern().search(text)
    if not match: return text.split('.')[0][:240].strip()
    setup=text[:match.start()].strip(' ,;:-')
    # Preserve a simple spatial relationship from the opening sentence without
    # including subsequent actions. This remains a best-effort fallback.
    sentence=text[:min((pos for pos in (text.find('.'),text.find('!'),text.find('?'),text.find('\n')) if pos>=0),default=len(text))]
    relation=re.search(r'\b(?:opposite|facing|across from|beside)\b',sentence[match.end():],re.I)
    if relation:
        tail=sentence[match.end()+relation.start():]
        next_action=action_pattern().search(tail)
        if next_action: tail=tail[:next_action.start()]
        tail=tail.strip(' ,;:-')[:200]
        if tail: setup=(setup+'; '+tail).strip('; ')
    return setup


def suggest_source_beats(scene):
    """Conservative local suggestions for an existing scene, without inference calls."""
    import re
    from types import SimpleNamespace
    action=action_pattern()
    beats=[]
    for index,segment in enumerate(scene.segments):
        if segment.kind != 'narration':
            continue
        for match in re.finditer(r'[^.!?\n]+[.!?]?',segment.text):
            sentence=match.group().strip()
            found=list(action.finditer(sentence))
            # A named effect following an emitting verb is the same event.
            found=[verb for position,verb in enumerate(found) if not (
                position and verb.group().casefold() in ('roar','roars') and
                re.match(r'(?:emit|emits|emitted|release|releases|released)',found[position-1].group(),re.I) and
                len(sentence[found[position-1].end():verb.start()]) < 24)]
            if not sentence or len(sentence)>240 or not found:
                continue
            # Keep source order and attach each action to its own exact excerpt.
            # The next verb begins a new beat, preventing a later climax from
            # being included in the earlier clip's motion direction.
            for number,verb in enumerate(found):
                begin=0 if number==0 else verb.start()
                end=found[number+1].start() if number+1<len(found) else len(sentence)
                excerpt=sentence[begin:end].strip()
                if not excerpt: continue
                lower=verb.group().casefold()
                if re.match(r'(?:run|ran|charg|leap|jump)',lower):
                    staging='Track the described subject with a stable camera and natural acceleration; preserve its established appearance.'
                elif re.match(r'(?:strik|struck|attack|fall|fell|land|brac|settle|impact|paraly|spin|spun)',lower):
                    staging='Use natural preparation, a readable trajectory, physical weight, follow-through and recovery; show a reaction only when the source describes one.'
                elif re.match(r'(?:crouch|tens|inhal|lift)',lower):
                    staging='Move the camera slowly toward the described subject; emphasize its balance and the weight of the pose.'
                elif re.match(r'(?:roar|open)',lower) or re.search(r'\broar\b',excerpt,re.I):
                    staging='Ease the camera toward the described subject; use natural breath and jaw movement, a readable silhouette and independent reactions. Keep any light controlled.'
                elif re.match(r'(?:cast|releas|emit|fus|transform)',lower):
                    staging='Keep any described supernatural effect localized, faces visible and exposure controlled; preserve anatomy unless the source describes a change.'
                else:
                    staging='Use restrained camera movement, believable motion and consistent character appearance and lighting.'
                beats.append(SimpleNamespace(segment_index=index,excerpt=excerpt,motion_prompt=(
                    f'Depict this source event at its narrated moment: {excerpt} {staging} '
                    'Include environmental consequences only when described.')))
                if len(beats)>=20:
                    return beats
    return beats


def source_sound_events(scene):
    """Identify a few explicit effects and approximate positions in the source."""
    import re
    patterns = (
        ('roar', r'\broar(?:s|ed|ing)?\b'),
        ('footsteps', r'\b(?:footsteps?|footfalls?)\b'),
        ('armor', r'\barmou?r\b'),
        ('impact', r'\b(?:impact|collid(?:e|es|ed)|struck|crash(?:es|ed)?)\b'),
        ('debris', r'\b(?:debris|falling (?:stones|rocks)|scattering gravel)\b'),
        ('wind', r'\bwind\b'), ('rain', r'\brain\b'),
        ('thunder', r'\bthunder\b'), ('fire', r'\bfire\b'),
        ('magic', r'\bmagic\b'), ('door', r'\bdoor\b'),
        ('birds', r'\bbirds?\b'), ('forest', r'\bforest\b'),
        ('ocean', r'\bocean\b'), ('crowd', r'\bcrowd\b'),
    )
    events=[]
    for effect,pattern in patterns:
        for segment in scene.segments:
            if segment.kind != 'narration': continue
            match=re.search(pattern,segment.text,re.I)
            if match:
                events.append((effect,segment.id,match.start()/max(1,len(segment.text))))
                break
    return events
