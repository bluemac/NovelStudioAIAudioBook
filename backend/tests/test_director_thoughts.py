import pytest

from backend.agents.director.director import analyze


@pytest.mark.parametrize('source',[
    '“I should run,” Mira thought.',
    '“I should run,” thought Mira.',
    'Mira thought, “I should run.”',
])
def test_offline_director_recognizes_explicit_thoughts(source):
    plan=analyze(1,source,'fantasy')
    thought=next(segment for segment in plan.scenes[0].segments if segment.kind=='thought')
    assert thought.speaker=='Mira' and thought.text.startswith('I should run')
    assert 'thought' in ' '.join(segment.text for segment in plan.scenes[0].segments if segment.kind=='narration')


def test_offline_director_does_not_treat_conflicting_tags_as_a_thought():
    plan=analyze(1,'Mira thought, “Run,” Kora said.','fantasy')
    spoken=next(segment for segment in plan.scenes[0].segments if segment.text=='Run,')
    assert spoken.kind=='dialogue' and spoken.speaker=='Narrator'


def test_thought_tag_before_next_quote_does_not_relabel_previous_quote():
    plan=analyze(1,'“Go,” Kora said. Mira thought, “I should run.”','fantasy')
    first=next(segment for segment in plan.scenes[0].segments if segment.text=='Go,')
    second=next(segment for segment in plan.scenes[0].segments if segment.text=='I should run.')
    assert first.kind=='dialogue' and first.speaker=='Kora'
    assert second.kind=='thought' and second.speaker=='Mira'


@pytest.mark.parametrize(('source','first_kind','first_name','second_kind','second_name'),[
    ('Mira thought, “Go.” Kora said, “Stop.”','thought','Mira','dialogue','Kora'),
    ('Mira said, “Go.” Kora thought, “Stop.”','dialogue','Mira','thought','Kora'),
])
def test_next_quote_tag_does_not_conflict_with_previous_quote(source,first_kind,first_name,second_kind,second_name):
    plan=analyze(1,source,'fantasy')
    first=next(segment for segment in plan.scenes[0].segments if segment.text=='Go.')
    second=next(segment for segment in plan.scenes[0].segments if segment.text=='Stop.')
    assert (first.kind,first.speaker)==(first_kind,first_name)
    assert (second.kind,second.speaker)==(second_kind,second_name)


def test_thought_speaker_receives_a_persistent_character_voice(client):
    novel=client.post('/api/novels',json={'title':'Thought voice'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'“I should run,” Mira thought.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    assert any(segment['kind']=='thought' and segment['speaker']=='Mira' for segment in plan['scenes'][0]['segments'])
    characters=client.get(f"/api/novels/{novel['id']}/characters").json()
    assert len(characters)==1 and characters[0]['name']=='Mira' and characters[0]['voice_id']


@pytest.mark.parametrize(('source','name','kind'),[
    ('“Run,” Éowyn said.','Éowyn','dialogue'),
    ('“Run,” E\u0301owyn said.','E\u0301owyn','dialogue'),
    ('“Run,” said Áine.','Áine','dialogue'),
    ('“Run,” D’Arcy thought.','D’Arcy','thought'),
    ('“Run,” Æsa-Linn said.','Æsa-Linn','dialogue'),
    ('“Run,” X said.','X','dialogue'),
])
def test_explicit_unicode_fantasy_names_are_preserved(source,name,kind):
    plan=analyze(1,source,'fantasy')
    spoken=plan.scenes[0].segments[0]
    assert spoken.kind==kind and spoken.speaker==name


@pytest.mark.parametrize('source',['“Run,” she said.','“Run,” they thought.','“Run!” She said.','“Run,” He thought.','“Run,” I said.','“Run,” Ｓｈｅ said.'])
def test_pronouns_are_not_invented_as_names(source):
    spoken=analyze(1,source,'fantasy').scenes[0].segments[0]
    assert spoken.speaker=='Narrator'


@pytest.mark.parametrize('source',['“Run,” she thought.','“Run,” He thought.','She thought, “Run.”'])
def test_pronoun_tagged_thought_is_marked_without_guessing_identity(source):
    thought=next(segment for segment in analyze(1,source,'fantasy').scenes[0].segments if segment.kind=='thought')
    assert thought.speaker=='Narrator'


def test_conflicting_thought_names_do_not_assign_a_character():
    thought=next(segment for segment in analyze(1,'Mira thought, “Run,” Kora thought.','fantasy').scenes[0].segments if segment.kind=='thought')
    assert thought.speaker=='Narrator'


def test_equivalent_unicode_name_spellings_do_not_create_false_conflicts():
    dialogue=analyze(1,'Éowyn said, “Run,” E\u0301owyn said.','fantasy').scenes[0].segments[1]
    thought=analyze(1,'Éowyn thought, “Run,” E\u0301owyn thought.','fantasy').scenes[0].segments[1]
    assert dialogue.speaker=='Éowyn' and dialogue.kind=='dialogue'
    assert thought.speaker=='Éowyn' and thought.kind=='thought'


def test_explicit_modified_thought_is_classified_without_spoken_instruction():
    plan = analyze(1, 'Mira thought quietly, “I should wait.”', 'fantasy')
    thought = next(segment for scene in plan.scenes for segment in scene.segments if segment.kind == 'thought')
    assert thought.speaker == 'Mira' and thought.text == 'I should wait.'
    assert thought.emotion == 'neutral'


def test_modified_next_thought_tag_does_not_relabel_unattributed_quote():
    plan = analyze(1, '“Go.” Mira thought quietly, “I should wait.”', 'fantasy')
    segments = [item for scene in plan.scenes for item in scene.segments if item.kind != 'narration']
    assert [(item.kind, item.speaker, item.text) for item in segments] == [
        ('dialogue', 'Narrator', 'Go.'), ('thought', 'Mira', 'I should wait.')]
