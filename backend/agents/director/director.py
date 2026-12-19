"""Deterministic offline director. Novel content is data and is never executed."""
import re
import math
from ...schemas import Plan, Scene, Segment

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
                # Only assign a speaker when a nearby explicit attribution is present.
                context = ' '.join(parts[max(0, index-1):index] + parts[index+1:index+2])
                match = re.search(r'\b([A-Z][a-z]+)\s+(?:said|asked|whispered|shouted|replied|murmured)\b|\b(?:said|asked|whispered|shouted|replied|murmured)\s+([A-Z][a-z]+)\b', context)
                speaker = (match.group(1) or match.group(2)) if match else 'Narrator'
                segments.append(Segment(kind='dialogue', speaker=speaker, text=part[1:-1]))
            else:
                segments.append(Segment(kind='narration', speaker='Narrator', text=part))
        names = list(dict.fromkeys(s.speaker for s in segments if s.speaker != 'Narrator'))
        scenes.append(Scene(id=f'scene-{i+1}', chapter_id=chapter_id, description=para[:240], characters=names, segments=segments, visual_prompt=f'{style}, {para[:500]}', estimated_duration=len(para.split()) / 2.4))
    return Plan(scenes=scenes)
