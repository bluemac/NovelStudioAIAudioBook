"""Deterministic offline director. Novel content is data and is never executed."""
import re
import math
import unicodedata
from ...schemas import Plan, Scene, Segment
from ...services.visual_style import visual_style_direction, is_live_action

# Attribution must be adjacent to a quotation. Searching an entire neighboring
# narration segment can mistakenly reuse an earlier speaker for later dialogue.
_NAME = r"([^\W\d_](?:[^\W\d_]|[\u0300-\u036f])*(?:[-'’][^\W\d_](?:[^\W\d_]|[\u0300-\u036f])*)*)"
_VERB = r'(?:said|asked|whispered|shouted|replied|murmured|answered|called|cried|muttered|exclaimed|yelled)'
# Limit optional modifiers to explicit delivery adverbs. Arbitrary words between
# a tag and quote can describe another action and are not reliable attribution.
_ADVERB = r'(?:softly|quietly|calmly|sharply|bitterly|firmly|weakly|nervously|urgently|angrily)'
_BEFORE = re.compile(rf'\b{_NAME}\s+{_VERB}(?:\s+{_ADVERB})?\s*[,;:—-]\s*$')
_AFTER = re.compile(rf'^\s*[,—-]?\s*(?:{_NAME}\s+{_VERB}\b|{_VERB}\s+{_NAME}\b)')
_THOUGHT_BEFORE = re.compile(rf'\b{_NAME}\s+thought(?:\s+{_ADVERB})?\s*[,;:—-]\s*$')
_THOUGHT_AFTER = re.compile(rf'^\s*[,—-]?\s*(?:{_NAME}\s+thought\b|thought\s+{_NAME}\b)')
_PRONOUNS = frozenset({'i', 'you', 'he', 'she', 'it', 'we', 'they'})
MAX_OFFLINE_SEGMENTS = 5000
MAX_AUTOMATIC_SEGMENT_CHARS = 4000


class DirectorInputLimitError(ValueError):
    """A chapter needs to be split before lossless offline analysis."""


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


def trailing_tag(after: str, pattern):
    match = pattern.match(after)
    if not match:
        return None
    # A tag followed only by an introduction delimiter belongs to the next
    # quotation, including when a recognized delivery adverb precedes it.
    remainder = after[match.end():].strip()
    if re.fullmatch(rf'(?:{_ADVERB}\s*)?[,;:—-]', remainder):
        return None
    return match


def conflicting_speaker_tags(before: str, after: str) -> bool:
    leading, trailing = _BEFORE.search(before), trailing_tag(after, _AFTER)
    thought_leading = _THOUGHT_BEFORE.search(before)
    thought_trailing = trailing_tag(after, _THOUGHT_AFTER)
    if (attributed_name(thought_leading) and attributed_name(trailing)) or (attributed_name(leading) and attributed_name(thought_trailing)):
        return True
    first_thought,last_thought=attributed_name(thought_leading),attributed_name(thought_trailing)
    if first_thought and last_thought and name_key(first_thought)!=name_key(last_thought): return True
    first,last=attributed_name(leading),attributed_name(trailing)
    return bool(first and last and name_key(first) != name_key(last))


def adjacent_speaker(before: str, after: str) -> str:
    leading = _BEFORE.search(before)
    trailing = trailing_tag(after, _AFTER)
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
    leading, trailing = _THOUGHT_BEFORE.search(before), trailing_tag(after, _THOUGHT_AFTER)
    spoken_trailing = trailing_tag(after, _AFTER)
    if attributed_name(_BEFORE.search(before)) or attributed_name(spoken_trailing): return None
    def thought_label(match):
        if not match: return None
        raw=next((group for group in match.groups() if group), '')
        return 'Narrator' if raw and (is_pronoun(raw) or len(raw) > 200) else attributed_name(match)
    names = [name for name in (thought_label(leading), thought_label(trailing)) if name]
    if not names: return None
    return names[0] if len({name_key(name) for name in names})==1 else 'Narrator'


def continuation_speaker(gap: str) -> str | None:
    """Tentatively connect a tagged quote to a pronoun-led action and next quote.

    This is a suggestion, never an explicit attribution: the pronoun may refer
    to someone else. Restrict it to one sentence in the same paragraph and let
    the editor require human review.
    """
    tag = _AFTER.match(gap)
    speaker = attributed_name(tag)
    if not tag or not speaker or '\n\n' in gap: return None
    remainder = gap[tag.end():]
    if not re.fullmatch(rf'\s*(?:{_ADVERB}\s*)?[.!?]\s*(?:He|She)\s+[^.!?\n]+[.!?]\s*', remainder): return None
    return speaker

def split_long_segment(text: str) -> list[str]:
    """Split at whitespace while retaining the original text exactly."""
    remaining=text; result=[]
    while len(remaining)>MAX_AUTOMATIC_SEGMENT_CHARS:
        matches=[match for match in re.finditer(r'\s+',remaining[:MAX_AUTOMATIC_SEGMENT_CHARS+1]) if match.start()]
        if matches:
            end=matches[-1].end()
        else:
            # An unusually long unbroken word remains intact. A paid provider
            # can reject it and ask the user to edit rather than changing text.
            cut=re.search(r'\s+',remaining[MAX_AUTOMATIC_SEGMENT_CHARS+1:])
            if not cut:break
            end=cut.end()+MAX_AUTOMATIC_SEGMENT_CHARS+1
        if not remaining[end:].strip(): break
        result.append(remaining[:end]);remaining=remaining[end:]
    if remaining:result.append(remaining)
    return result


def split_quoted_parts(text: str) -> list[str]:
    """Split only matching quote pairs; keep malformed delimiters in source.

    A mismatched closer is consumed as narration so it cannot be reused as an
    opening quote for unrelated later text. A new curly opener can still start
    an independently matched quotation. Token scanning remains linear.
    """
    tokens = list(re.finditer(r'[“”"]', text))
    parts = []; source_start = 0; index = 0
    while index < len(tokens):
        opening = tokens[index]
        if opening.group() == '”' or index + 1 >= len(tokens):
            index += 1; continue
        closing = tokens[index + 1]
        expected = '”' if opening.group() == '“' else '"'
        if closing.group() == expected and text[opening.end():closing.start()].strip():
            parts.extend((text[source_start:opening.start()], text[opening.start():closing.end()]))
            source_start = closing.end(); index += 2
        elif closing.group() == '“':
            index += 1
        else:
            index += 2
    parts.append(text[source_start:])
    return parts


def transcript_scenes(paragraphs: list[str]) -> list[str]:
    """Group long single-line-break transcripts into manageable visual scenes."""
    result=[]
    for para in paragraphs:
        if len(para) <= 1200 or para.count('\n') < 2:
            result.append(para)
            continue
        current=[]; size=0
        for line in para.splitlines():
            if current and size + len(line) + 1 > 900:
                result.append('\n'.join(current)); current=[]; size=0
            current.append(line); size+=len(line)+1
        if current: result.append('\n'.join(current))
    return result


def analyze(chapter_id: int, text: str, style: str) -> Plan:
    # ASR transcripts commonly use single newlines for utterances without
    # quotation marks. Give the indexed Director individual source boundaries.
    unquoted_transcript = len(text) > 1200 and text.count('\n') >= 3 and not re.search(r'[“”"]', text)
    paragraphs = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]
    if not paragraphs: paragraphs = [text.strip()]
    paragraphs = transcript_scenes(paragraphs)
    # Keep long chapters within the validated scene limit without dropping text.
    if len(paragraphs) > 100:
        group_size = math.ceil(len(paragraphs) / 100)
        paragraphs = ['\n\n'.join(paragraphs[i:i + group_size]) for i in range(0, len(paragraphs), group_size)]
    scenes = []
    segment_count = 0
    for i, para in enumerate(paragraphs):
        # Scan once so malformed or densely repeated quote marks cannot
        # rewrite the source or cause repeated rescans of untrusted text.
        parts = para.splitlines() if unquoted_transcript else split_quoted_parts(para)
        segments = []
        for index, part in enumerate(parts):
            part = part.strip()
            if not part: continue
            if not unquoted_transcript and index % 2 == 1 and part[1:-1].strip():
                before=parts[index - 1] if index else ''
                after=parts[index + 1] if index + 1 < len(parts) else ''
                thought=adjacent_thought(before,after)
                speaker=thought or adjacent_speaker(before,after)
                kind,content=('thought' if thought else 'dialogue'),part[1:-1]
                inferred = bool(kind == 'dialogue' and speaker == 'Narrator' and index >= 3
                    and not conflicting_speaker_tags(before,after) and continuation_speaker(before))
                if inferred: speaker = continuation_speaker(before)
            else:
                kind,speaker,content='narration','Narrator',part
                inferred = False
            chunks=split_long_segment(content)
            segment_count += len(chunks)
            if segment_count > MAX_OFFLINE_SEGMENTS:
                raise DirectorInputLimitError('Chapter has too many speech and narration segments; split it into smaller chapters before analysis.')
            segments.extend(Segment(kind=kind,speaker=speaker,text=chunk,
                                    speaker_needs_review=inferred,
                                    director_needs_review=kind=='narration' and bool(re.search(r'[“”"]',chunk)),
                                    pause_after=0 if n < len(chunks)-1 else 0.25)
                            for n,chunk in enumerate(chunks))
        names = list(dict.fromkeys(s.speaker for s in segments if s.speaker != 'Narrator'))
        if is_live_action(style):
            # Do not include the entire paragraph: it can reveal a later climax
            # in the opening image. Keep only the setup before the first action.
            from ...services.cinematic_planning import opening_setup
            setup=opening_setup(para)
            visual=f'{visual_style_direction(style)}, opening composition: {setup or "establish the setting and subjects"}'
        else:
            visual=f'{visual_style_direction(style)}, {para[:500]}'
        scenes.append(Scene(id=f'scene-{i+1}', chapter_id=chapter_id, description=para[:240], characters=names, segments=segments, visual_prompt=visual, estimated_duration=len(para.split()) / 2.4))
    return Plan(scenes=scenes)
