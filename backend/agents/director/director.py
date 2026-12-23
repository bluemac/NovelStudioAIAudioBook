"""Deterministic offline director. Novel content is data and is never executed."""
import re
import math
import unicodedata
from ...schemas import Plan, Scene, Segment

# Attribution must be adjacent to a quotation. Searching an entire neighboring
# narration segment can mistakenly reuse an earlier speaker for later dialogue.
_NAME = r"([^\W\d_](?:[^\W\d_]|[\u0300-\u036f])*(?:[-'’][^\W\d_](?:[^\W\d_]|[\u0300-\u036f])*)*)"
_VERB = r'(?:said|asked|whispered|shouted|replied|murmured)'
_BEFORE = re.compile(rf'\b{_NAME}\s+{_VERB}\s*[,;:—-]\s*$')
_AFTER = re.compile(rf'^\s*[,—-]?\s*(?:{_NAME}\s+{_VERB}\b|{_VERB}\s+{_NAME}\b)')
_THOUGHT_BEFORE = re.compile(rf'\b{_NAME}\s+thought\s*[,;:—-]\s*$')
_THOUGHT_AFTER = re.compile(rf'^\s*[,—-]?\s*(?:{_NAME}\s+thought\b|thought\s+{_NAME}\b)')
_PRONOUNS = frozenset({'i', 'you', 'he', 'she', 'it', 'we', 'they'})


def is_pronoun(name: str) -> bool:
    return unicodedata.normalize('NFKC',name).casefold() in _PRONOUNS


def is_attributable_name(name: str) -> bool:
    # Match the validated Segment speaker limit; imported prose can contain
    # arbitrarily long words that resemble an attribution but are not names.
    return bool(name and len(name) <= 200 and name[0].isupper() and not is_pronoun(name))


def attributed_name(match) -> str | None:
    if not match: return None
    name=next((group for group in match.groups() if group), '')
    return name if is_attributable_name(name) else None


def name_key(name: str) -> str:
    return unicodedata.normalize('NFKC',name).casefold()


def conflicting_speaker_tags(before: str, after: str) -> bool:
    leading, trailing = _BEFORE.search(before), _AFTER.match(after)
    # A tag ending in a comma immediately before the next quote is its
    # introduction, rather than a conflicting attribution of this quote.
    if trailing and after[trailing.end():].strip() in (',', ':', '—', '-'):
        trailing = None
    thought_trailing = _THOUGHT_AFTER.match(after)
    if thought_trailing and after[thought_trailing.end():].strip() in (',', ':', '—', '-'):
        thought_trailing = None
    if (attributed_name(_THOUGHT_BEFORE.search(before)) and attributed_name(trailing)) or (attributed_name(leading) and attributed_name(thought_trailing)):
        return True
    first,last=attributed_name(leading),attributed_name(trailing)
    return bool(first and last and name_key(first) != name_key(last))


def adjacent_speaker(before: str, after: str) -> str:
    leading = _BEFORE.search(before)
    trailing = _AFTER.match(after)
    # Contradictory adjacent tags are ambiguous. Do not silently pick one.
    if conflicting_speaker_tags(before, after):
        return 'Narrator'
    if attributed_name(leading):
        return attributed_name(leading)
    if attributed_name(trailing):
        return attributed_name(trailing)
    return 'Narrator'


def adjacent_thought(before: str, after: str) -> str | None:
    """Recognize only unambiguous, explicitly tagged quoted thoughts."""
    leading, trailing = _THOUGHT_BEFORE.search(before), _THOUGHT_AFTER.match(after)
    # A trailing tag ending with a comma may introduce the next quotation.
    if trailing and after[trailing.end():].strip() in (',', ':', '—', '-'): trailing = None
    spoken_trailing = _AFTER.match(after)
    if spoken_trailing and after[spoken_trailing.end():].strip() in (',', ':', '—', '-'): spoken_trailing = None
    if attributed_name(_BEFORE.search(before)) or attributed_name(spoken_trailing): return None
    def thought_label(match):
        if not match: return None
        raw=next((group for group in match.groups() if group), '')
        return 'Narrator' if raw and (is_pronoun(raw) or len(raw) > 200) else attributed_name(match)
    names = [name for name in (thought_label(leading), thought_label(trailing)) if name]
    if not names: return None
    return names[0] if len({name_key(name) for name in names})==1 else 'Narrator'


def analyze(chapter_id: int, text: str, style: str) -> Plan:
    paragraphs = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]
    if not paragraphs: paragraphs = [text.strip()]
    # Keep long chapters within the validated scene limit without dropping text.
    if len(paragraphs) > 100:
        group_size = math.ceil(len(paragraphs) / 100)
        paragraphs = ['\n\n'.join(paragraphs[i:i + group_size]) for i in range(0, len(paragraphs), group_size)]
    scenes = []
    for i, para in enumerate(paragraphs):
        parts = re.split(r'([“"][^”"]+[”"])', para)
        segments = []
        for index, part in enumerate(parts):
            part = part.strip()
            if not part: continue
            if part[0] in '“"' and part[-1] in '”"' and part[1:-1].strip():
                before=parts[index - 1] if index else ''
                after=parts[index + 1] if index + 1 < len(parts) else ''
                thought=adjacent_thought(before,after)
                speaker=thought or adjacent_speaker(before,after)
                segments.append(Segment(kind='thought' if thought else 'dialogue', speaker=speaker, text=part[1:-1]))
            else:
                segments.append(Segment(kind='narration', speaker='Narrator', text=part))
        names = list(dict.fromkeys(s.speaker for s in segments if s.speaker != 'Narrator'))
        scenes.append(Scene(id=f'scene-{i+1}', chapter_id=chapter_id, description=para[:240], characters=names, segments=segments, visual_prompt=f'{style}, {para[:500]}', estimated_duration=len(para.split()) / 2.4))
    return Plan(scenes=scenes)
