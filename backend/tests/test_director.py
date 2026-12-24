

def test_oversized_attribution_falls_back_without_losing_chapter(client):
    long_name = 'A' * 201
    source = f'{long_name} said, “Run.”\n\n{long_name} thought, “Hide.”'
    novel = client.post('/api/novels', json={'title': 'Long attribution'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'number': 1, 'title': 'One', 'text': source}).json()
    response = client.post(f"/api/chapters/{chapter['id']}/analyze")
    assert response.status_code == 200, response.text
    segments = [segment for scene in response.json()['scenes'] for segment in scene['segments']]
    assert [(segment['kind'], segment['speaker'], segment['text']) for segment in segments if segment['kind'] != 'narration'] == [
        ('dialogue', 'Narrator', 'Run.'), ('thought', 'Narrator', 'Hide.')]
    assert sum(long_name in segment['text'] for segment in segments) == 2
    assert client.get(f"/api/novels/{novel['id']}/characters").json() == []


def test_maximum_length_attribution_remains_a_speaker():
    from backend.agents.director.director import analyze
    name = 'A' * 200
    plan = analyze(1, f'{name} said, “Run.”', 'fantasy')
    dialogue = next(segment for segment in plan.scenes[0].segments if segment.kind == 'dialogue')
    assert dialogue.speaker == name


def test_oversized_scene_character_rejects_plan_without_partial_changes(client):
    import copy
    novel = client.post('/api/novels', json={'title': 'Invalid scene name'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'number': 1, 'title': 'One', 'text': 'A dragon slept.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    url = f"/api/chapters/{chapter['id']}/plan-revisions"
    original = client.get(url).json()
    changed = copy.deepcopy(original['plan'])
    changed['scenes'][0]['characters'] = ['New Character', 'A' * 201]
    response = client.put(url, json={'expected_revision': original['current_revision'], 'plan': changed})
    assert response.status_code == 422
    assert 'cannot exceed 200' in response.text
    assert client.get(url).json()['current_revision'] == original['current_revision']
    assert client.get(f"/api/novels/{novel['id']}/characters").json() == []


def test_long_narration_is_split_without_losing_source_text():
    from backend.agents.director.director import MAX_AUTOMATIC_SEGMENT_CHARS, analyze
    from backend.providers.director import preserves_full_source

    source = ('Ancient stone guarded the lantern. ' * 500).strip()
    plan = analyze(1, source, 'fantasy')
    segments = plan.scenes[0].segments
    assert len(segments) > 1
    assert ''.join(segment.text for segment in segments) == source
    assert all(len(segment.text) <= MAX_AUTOMATIC_SEGMENT_CHARS + 1 for segment in segments)
    assert preserves_full_source(source, plan)


def test_long_unbroken_word_and_quoted_dialogue_are_not_altered():
    from backend.agents.director.director import analyze
    from backend.providers.director import preserves_full_source

    word = 'x' * 5000
    assert analyze(1, word, 'fantasy').scenes[0].segments[0].text == word
    source = 'Mira said, “' + ('run ' * 1500).strip() + '.”'
    plan = analyze(1, source, 'fantasy')
    spoken = [s for s in plan.scenes[0].segments if s.kind == 'dialogue']
    assert len(spoken) > 1
    assert ''.join(s.text for s in spoken) == ('run ' * 1500).strip() + '.'
    assert all(s.speaker == 'Mira' for s in spoken)
    assert all(s.pause_after == 0 for s in spoken[:-1])
    assert preserves_full_source(source, plan)


def test_full_plan_director_splits_long_speech_without_losing_metadata(monkeypatch):
    import httpx
    from backend.providers import director
    from backend.schemas import Plan, Scene, Segment

    speech = ('Run toward the open gate. ' * 300).strip()
    source = f'“{speech}”'
    original = Segment(kind='dialogue',speaker='Mira',text=speech,emotion='fear',pause_after=0.8)
    plan = Plan(scenes=[Scene(id='scene-1',chapter_id=1,description='A warning',
        visual_prompt='fantasy',segments=[original])])
    monkeypatch.setattr(director,'bounded_post',lambda *args,**kwargs:httpx.Response(200,json={'message':{'content':plan.model_dump_json()}},request=httpx.Request('POST','http://localhost/fixture')))
    result = director.OllamaDirector('http://localhost:11434','fixture').analyze(1,source,'fantasy')
    segments = result.scenes[0].segments
    assert len(segments)>1 and ''.join(s.text for s in segments)==speech
    assert len({s.id for s in segments})==len(segments)
    assert all(s.speaker=='Mira' and s.emotion=='fear' and s.speaker_needs_review for s in segments)
    assert all(s.pause_after==0 for s in segments[:-1]) and segments[-1].pause_after==0.8
    assert director.preserves_full_source(source,result)


def test_full_plan_splitting_does_not_invent_subtitle_alignment():
    from backend.providers.director import split_model_speech
    from backend.schemas import Plan, Scene, Segment

    segment=Segment(kind='narration',speaker='Narrator',text='word '*1200,subtitle_text='A custom caption')
    plan=Plan(scenes=[Scene(id='1',chapter_id=1,description='A scene',visual_prompt='fantasy',segments=[segment])])
    assert len(split_model_speech(plan).scenes[0].segments)==1


def test_source_fidelity_accepts_quotation_without_adjacent_spaces():
    from backend.agents.director.director import analyze
    from backend.providers.director import preserves_full_source
    for source in ('Mira said,“Go!”', '“Go!”Mira said.', 'Mira said, “  Go!  ”'):
        assert preserves_full_source(source, analyze(1,source,'fantasy'))
