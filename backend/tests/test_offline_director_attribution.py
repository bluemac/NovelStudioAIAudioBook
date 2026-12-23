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


def test_original_sample_leaves_unattributed_continuation_for_review():
    from pathlib import Path
    sample=(Path(__file__).resolve().parents[2]/'sample'/'the-lantern-at-worlds-end.txt').read_text()
    spoken=dialogue(sample)
    assert ('You came anyway,','Rowan') in spoken
    assert ('I thought the mountains would turn you back.','Narrator') in spoken
