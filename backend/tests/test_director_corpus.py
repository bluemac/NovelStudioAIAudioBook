"""Compact original examples used to detect familiar attribution failures."""
import json
from pathlib import Path

import pytest

from backend.agents.director.director import analyze

CASES = json.loads((Path(__file__).parent / 'fixtures' / 'director_attribution.json').read_text())


@pytest.mark.parametrize('case', CASES, ids=lambda case: case['name'])
def test_offline_attribution_corpus(case):
    plan = analyze(1, case['source'], 'fantasy')
    segments = [segment for scene in plan.scenes for segment in scene.segments]
    actual = [[segment.kind, segment.speaker, segment.text] for segment in segments
              if segment.kind in ('dialogue', 'thought')]
    assert actual == case['spoken']
    spoken = [segment for segment in segments if segment.kind in ('dialogue','thought')]
    assert all(spoken[index].speaker_needs_review for index in case.get('review_indices',[]))
    # The parser removes quote marks and normalizes spacing, but must preserve words.
    normalize = lambda value: ''.join(value.split()).replace('“', '').replace('”', '').replace('"', '')
    assert normalize(' '.join(segment.text for segment in segments)) == normalize(case['source'])
