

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
