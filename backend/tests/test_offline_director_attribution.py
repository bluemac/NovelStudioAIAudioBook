import pytest
from backend.agents.director.director import analyze


def dialogue(text):
    return [(segment.text, segment.speaker) for scene in analyze(1, text, 'fantasy').scenes
            for segment in scene.segments if segment.kind == 'dialogue']


def test_nearby_speaker_tags_do_not_bleed_between_lines():
    assert dialogue('“Run,” Mira said. “Wait,” Rowan replied.') == [('Run,', 'Mira'), ('Wait,', 'Rowan')]
    assert dialogue('Mira said, “Run.” Rowan replied, “Wait.”') == [('Run.', 'Mira'), ('Wait.', 'Rowan')]


def test_unattributed_dialogue_does_not_reuse_earlier_speaker():
    assert dialogue('“Run,” Mira said. The tower shook. “Wait!”') == [('Run,', 'Mira'), ('Wait!', 'Narrator')]


def test_trailing_inverted_attribution():
    assert dialogue('“Look,” whispered Mira.') == [('Look,', 'Mira')]


def test_conflicting_tags_are_not_guessed():
    assert dialogue('Mira said, “Run,” Rowan said.') == [('Run,', 'Narrator')]


def test_original_sample_suggests_rowan_for_continuation_with_review():
    from pathlib import Path
    sample=(Path(__file__).resolve().parents[2]/'sample'/'the-lantern-at-worlds-end.txt').read_text()
    plan=analyze(1,sample,'fantasy')
    spoken=[segment for scene in plan.scenes for segment in scene.segments if segment.kind=='dialogue']
    assert any(segment.text=='You came anyway,' and segment.speaker=='Rowan' for segment in spoken)
    later=next(segment for segment in spoken if segment.text=='I thought the mountains would turn you back.')
    assert later.speaker=='Rowan' and later.speaker_needs_review


@pytest.mark.parametrize('source',[
    '“Go,” Mira said. The tower shook. “Wait!”',
    '“Go,” Mira said. She paused. Rowan entered. “Wait!”',
    '“Go,” Mira said.\n\nShe paused. “Wait!”',
    '“Go,” Mira thought. She paused. “Wait!”',
])
def test_continuation_does_not_guess_without_a_matching_pattern(source):
    assert dialogue(source)[-1][1]=='Narrator'


def test_explicit_leading_delivery_adverb_preserves_speaker_without_guessing_emotion():
    plan = analyze(1, 'Mira whispered softly, “Stay.”', 'fantasy')
    segment = next(segment for scene in plan.scenes for segment in scene.segments if segment.kind == 'dialogue')
    assert segment.speaker == 'Mira' and segment.text == 'Stay.'
    assert segment.emotion == 'neutral'
    assert dialogue('Mira walked slowly, “Stay.”') == [('Stay.', 'Narrator')]


def test_conflicting_modified_attribution_remains_unassigned():
    assert dialogue('Mira said softly, “Run,” Rowan said.') == [('Run,', 'Narrator')]


@pytest.mark.parametrize('verb', ['answered', 'called', 'cried', 'muttered', 'exclaimed', 'yelled'])
def test_additional_explicit_speech_tags_are_recognized(verb):
    assert dialogue(f'Mira {verb}, “Stay.”') == [('Stay.', 'Mira')]
    assert dialogue(f'“Stay,” Mira {verb}.') == [('Stay,', 'Mira')]


@pytest.mark.parametrize('tag', ['said', 'said softly', 'whispered quietly'])
def test_next_quote_introduction_does_not_attribute_previous_untagged_quote(tag):
    assert dialogue(f'“Go.” Mira {tag}, “Stop.”') == [('Go.', 'Narrator'), ('Stop.', 'Mira')]


def test_trailing_adverb_after_completed_tag_still_attributes_current_quote():
    assert dialogue('“Go,” Mira said quietly. “Stop.”') == [('Go,', 'Mira'), ('Stop.', 'Narrator')]


def test_unmatched_opening_quotes_do_not_cause_quadratic_scanning():
    import subprocess
    import sys
    code = ("from backend.agents.director.director import analyze; "
            "source='“a'*60000; plan=analyze(1,source,'fantasy'); "
            "assert ''.join(s.text for c in plan.scenes for s in c.segments)==source")
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr


def test_nested_opening_quote_preserves_unmatched_source_text():
    plan = analyze(1, 'The sign read “broken “Run” now.', 'fantasy')
    segments = [segment for scene in plan.scenes for segment in scene.segments]
    assert any(segment.text == 'Run' and segment.kind == 'dialogue' for segment in segments)
    assert ''.join(segment.text for segment in segments).replace(' ', '').replace('“', '') == 'ThesignreadbrokenRunnow.'


def test_dialogue_dense_chapter_fails_clearly_without_saving_partial_plan(client):
    from backend.agents.director.director import MAX_OFFLINE_SEGMENTS
    novel = client.post('/api/novels', json={'title': 'Dense dialogue'}).json()
    source = ' '.join(['“a”'] * (MAX_OFFLINE_SEGMENTS + 1))
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={
        'title': 'Dense', 'number': 1, 'text': source}).json()
    response = client.post(f"/api/chapters/{chapter['id']}/analyze")
    assert response.status_code == 422
    assert 'split it into smaller chapters' in response.json()['detail']
    revision = client.get(f"/api/chapters/{chapter['id']}/plan-revisions").json()
    assert revision['current_revision'] == 0 and revision['plan'] is None
    assert client.get(f"/api/novels/{novel['id']}/characters").json() == []


def test_offline_segment_limit_accepts_exact_boundary():
    from backend.agents.director.director import MAX_OFFLINE_SEGMENTS
    plan = analyze(1, ' '.join(['“a”'] * MAX_OFFLINE_SEGMENTS), 'fantasy')
    assert sum(len(scene.segments) for scene in plan.scenes) == MAX_OFFLINE_SEGMENTS


@pytest.mark.parametrize('source', ['“A broken quote" Mira said.', '"A broken quote” Mira said.'])
def test_mismatched_quote_delimiters_are_preserved_as_narration(source):
    from backend.providers.director import preserves_full_source
    plan=analyze(1,source,'fantasy')
    assert preserves_full_source(source,plan)
    assert [(segment.kind,segment.text) for scene in plan.scenes for segment in scene.segments] == [('narration',source)]
    assert plan.scenes[0].segments[0].director_needs_review is True


def test_mismatched_closers_do_not_become_openers_for_later_text():
    from backend.providers.director import preserves_full_source
    source='“Run" Mira said. "Stay” Rowan said.'
    plan=analyze(1,source,'fantasy')
    assert preserves_full_source(source,plan)
    assert [(segment.kind,segment.text) for scene in plan.scenes for segment in scene.segments]==[('narration',source)]
    assert plan.scenes[0].segments[0].director_needs_review is True


def test_malformed_prefix_is_not_reclassified_as_a_valid_quotation():
    from backend.providers.director import preserves_full_source
    source='"b”"A"'
    plan=analyze(1,source,'fantasy')
    segments=plan.scenes[0].segments
    assert [(segment.kind,segment.text) for segment in segments]==[('narration','"b”'),('dialogue','A')]
    assert segments[0].director_needs_review and preserves_full_source(source,plan)


def test_empty_quotation_remains_in_the_same_narration_segment():
    from backend.providers.director import preserves_full_source
    source='" ",'
    plan=analyze(1,source,'fantasy')
    assert [(segment.kind,segment.text) for segment in plan.scenes[0].segments]==[('narration',source)]
    assert preserves_full_source(source,plan)


def test_offline_analysis_preserves_punctuation_and_malformed_quotes():
    import random
    from backend.providers.director import preserves_full_source
    rng=random.Random(91)
    for _ in range(250):
        source=''.join(rng.choice(['A','b',' ','\n','“','”','"','.',',','🕯️']) for _ in range(rng.randrange(1,150))).strip()
        if source: assert preserves_full_source(source,analyze(1,source,'fantasy')),repr(source)


def test_inferred_continuation_review_persists_through_plan_save(client):
    novel=client.post('/api/novels',json={'title':'Continuation review'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“Come,” Rowan said. He opened the gate. “Follow.”'}).json()
    path=f"/api/chapters/{chapter['id']}"
    analyzed=client.post(path+'/analyze').json()
    segment=next(s for scene in analyzed['scenes'] for s in scene['segments'] if s['text']=='Follow.')
    assert segment['speaker']=='Rowan' and segment['speaker_needs_review'] is True
    assert client.put(path+'/plan',json=analyzed).status_code==200
    import json
    saved=json.loads(client.get(path).json()['plan'])
    assert next(s for scene in saved['scenes'] for s in scene['segments'] if s['text']=='Follow.')['speaker_needs_review'] is True
