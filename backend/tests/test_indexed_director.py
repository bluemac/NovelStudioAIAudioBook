import json
import httpx
import pytest
from backend.providers.director import OllamaDirector, MAX_INDEXED_REQUEST_CHARS
from backend.schemas import Plan


def fake_response(payload):
    return httpx.Response(200, json={'message':{'content':json.dumps(payload)}}, request=httpx.Request('POST', 'http://localhost/api/chat'))


def test_ollama_response_size_is_bounded_during_stream(monkeypatch):
    from backend.providers import director
    original_client = httpx.Client
    events = {'chunks': 0, 'closed': False}

    class LargeBody(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(40):
                events['chunks'] += 1
                yield b'x' * 100_000
        def close(self): events['closed'] = True

    def client_factory(**kwargs):
        assert kwargs['trust_env'] is False and kwargs['follow_redirects'] is False
        return original_client(transport=httpx.MockTransport(lambda request: httpx.Response(200, stream=LargeBody())), **kwargs)

    monkeypatch.setattr(director.httpx, 'Client', client_factory)
    with pytest.raises(RuntimeError, match='response is too large'):
        OllamaDirector('http://localhost:11434', 'test').analyze(1, 'A star.', 'fantasy')
    assert events['chunks'] == 21
    assert events['closed']


def test_bounded_response_handles_compressed_json(monkeypatch):
    import gzip
    from backend.providers import director
    original_client = httpx.Client
    compressed = gzip.compress(b'{"message":{"content":"ok"}}')
    def client_factory(**kwargs):
        return original_client(transport=httpx.MockTransport(lambda request: httpx.Response(
            200, headers={'content-encoding':'gzip'}, stream=httpx.ByteStream(compressed))), **kwargs)
    monkeypatch.setattr(director.httpx, 'Client', client_factory)
    response = director.bounded_post('http://localhost/api/chat', json={}, timeout=10, trust_env=False)
    assert response.json()['message']['content'] == 'ok'


def test_bounded_response_handles_zlib_deflate(monkeypatch):
    import zlib
    from backend.providers import director
    original_client=httpx.Client
    compressed=zlib.compress(b'{"value":3}')
    def client_factory(**kwargs):
        return original_client(transport=httpx.MockTransport(lambda request:httpx.Response(
            200,headers={'content-encoding':'deflate'},stream=httpx.ByteStream(compressed))),**kwargs)
    monkeypatch.setattr(director.httpx,'Client',client_factory)
    assert director.bounded_post('http://localhost/api/chat',json={},timeout=10,trust_env=False).json()=={'value':3}


def test_bounded_response_rejects_compressed_expansion_before_accepting_body(monkeypatch):
    import gzip
    from backend.providers import director
    original_client=httpx.Client
    compressed=gzip.compress(b'x' * (director.MAX_DIRECTOR_RESPONSE_BYTES + 100_000))
    def client_factory(**kwargs):
        return original_client(transport=httpx.MockTransport(lambda request:httpx.Response(
            200, headers={'content-encoding':'gzip'}, stream=httpx.ByteStream(compressed))), **kwargs)
    monkeypatch.setattr(director.httpx,'Client',client_factory)
    with pytest.raises(RuntimeError, match='response is too large'):
        director.bounded_post('http://localhost/api/chat',json={},timeout=10,trust_env=False)


@pytest.mark.parametrize('encoding,body', [('gzip', b'not a gzip stream'), ('br', b'unsupported')])
def test_bounded_response_rejects_invalid_or_unsupported_encoding(monkeypatch,encoding,body):
    from backend.providers import director
    original_client=httpx.Client
    def client_factory(**kwargs):
        return original_client(transport=httpx.MockTransport(lambda request:httpx.Response(
            200,headers={'content-encoding':encoding},stream=httpx.ByteStream(body))),**kwargs)
    monkeypatch.setattr(director.httpx,'Client',client_factory)
    with pytest.raises(RuntimeError):
        director.bounded_post('http://localhost/api/chat',json={},timeout=10,trust_env=False)


def test_indexed_director_preserves_source_text_and_applies_annotations(monkeypatch):
    def post(url, **kwargs):
        assert kwargs['trust_env'] is False
        data = json.loads(kwargs['json']['messages'][1]['content'])
        assert data['scenes'][0]['segments'][0]['text'] == 'Do not alter me.'
        return fake_response({'scenes':[{'index':0,'description':'Lantern','visual_prompt':'A blue lantern','segments':[{'index':0,'speaker':'Mira','emotion':'fear'}]}]})
    monkeypatch.setattr('backend.providers.director.bounded_post', post)
    plan = OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(7,'Do not alter me.','fantasy')
    assert plan.scenes[0].segments[0].text == 'Do not alter me.'
    assert plan.scenes[0].segments[0].speaker == 'Narrator'
    assert plan.scenes[0].visual_prompt == 'fantasy, A blue lantern'
    assert plan.scenes[0].chapter_id == 7


@pytest.mark.parametrize('annotations', [
    {'scenes':[{'index':1,'description':'Bad','visual_prompt':'Bad'}]},
    {'scenes':[{'index':0,'description':'Bad','visual_prompt':'Bad','segments':[{'index':3,'speaker':'Mira'}]}]},
    {'scenes':[{'index':0,'description':'One','visual_prompt':'A'},{'index':0,'description':'Two','visual_prompt':'B'}]},
])
def test_indexed_director_rejects_invalid_indices(monkeypatch, annotations):
    monkeypatch.setattr('backend.providers.director.bounded_post', lambda *args, **kwargs: fake_response(annotations))
    with pytest.raises(ValueError):
        OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,'A lantern glowed.','fantasy')


def test_indexed_director_rejects_missing_scenes(monkeypatch):
    monkeypatch.setattr('backend.providers.director.bounded_post', lambda *args, **kwargs: fake_response({'scenes':[{'index':0,'description':'One','visual_prompt':'A'}]}))
    with pytest.raises(ValueError, match='omitted'):
        OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,'First scene.\n\nSecond scene.','fantasy')


def test_indexed_director_retains_active_continuity(monkeypatch):
    monkeypatch.setattr('backend.providers.director.bounded_post', lambda *args, **kwargs: fake_response({'scenes':[{'index':0,'description':'Mira','visual_prompt':'A hero'}]}))
    context = [{'category':'appearance','subject':'Mira','content':'silver hair'}]
    result = OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,'Mira arrived.','fantasy',context)
    assert 'Mira: silver hair' in result.scenes[0].visual_prompt


def test_uncertain_model_does_not_erase_explicit_source_attribution(monkeypatch):
    payload = {'scenes':[{'index':0,'description':'Mira','visual_prompt':'A hero','segments':[{'index':0,'speaker':'Narrator'}]}]}
    monkeypatch.setattr('backend.providers.director.bounded_post', lambda *args, **kwargs: fake_response(payload))
    result = OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,'“Run!” Mira said.','fantasy')
    assert result.scenes[0].segments[0].speaker == 'Mira'


def test_indexed_mode_is_configurable_and_invalid_modes_fail(monkeypatch):
    from backend.providers.director import configured_director
    monkeypatch.setenv('DIRECTOR_PROVIDER', 'ollama')
    monkeypatch.setenv('OLLAMA_MODEL', 'test')
    monkeypatch.setenv('OLLAMA_ANALYSIS_MODE', 'indexed')
    assert configured_director().mode == 'indexed'
    monkeypatch.setenv('OLLAMA_ANALYSIS_MODE', 'unsupported')
    with pytest.raises(ValueError, match='OLLAMA_ANALYSIS_MODE'):
        configured_director()


def test_indexed_director_does_not_override_explicit_speaker(monkeypatch):
    payload = {'scenes':[{'index':0,'description':'Mira','visual_prompt':'A hero','segments':[{'index':0,'speaker':'Rowan'}]}]}
    monkeypatch.setattr('backend.providers.director.bounded_post', lambda *args, **kwargs: fake_response(payload))
    result = OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,'“Run!” Mira said. Rowan watched.','fantasy')
    assert result.scenes[0].segments[0].speaker == 'Mira'


def test_model_cannot_override_conflicting_source_tags(monkeypatch):
    payload = {'scenes': [{'index': 0, 'description': 'Scene', 'visual_prompt': 'Sky',
                           'segments': [{'index': 1, 'speaker': 'Mira'}]}]}
    monkeypatch.setattr('backend.providers.director.bounded_post', lambda *args, **kwargs: fake_response(payload))
    result = OllamaDirector('http://localhost:11434', 'test', mode='indexed').analyze(
        1, 'Mira said, “Run,” Rowan said.', 'fantasy')
    assert result.scenes[0].segments[1].speaker == 'Narrator'


def test_model_preserves_explicit_thought_and_cannot_override_mixed_tags(monkeypatch):
    payload={'scenes':[{'index':0,'description':'Scene','visual_prompt':'Sky','segments':[{'index':1,'speaker':'Kora','kind':'dialogue'}]}]}
    monkeypatch.setattr('backend.providers.director.bounded_post',lambda *args,**kwargs:fake_response(payload))
    director=OllamaDirector('http://localhost:11434','test',mode='indexed')
    thought=director.analyze(1,'Mira thought, “Run.”','fantasy').scenes[0].segments[1]
    assert thought.kind=='thought' and thought.speaker=='Mira'
    mixed=director.analyze(1,'Mira thought, “Run,” Kora said.','fantasy').scenes[0].segments[1]
    assert mixed.kind=='dialogue' and mixed.speaker=='Narrator'


def test_indexed_director_rejects_invented_speaker_but_allows_grounded_one(monkeypatch):
    payload = {'scenes':[{'index':0,'description':'A voice','visual_prompt':'A hero','segments':[{'index':1,'speaker':'Rowan'}]}]}
    monkeypatch.setattr('backend.providers.director.bounded_post', lambda *args, **kwargs: fake_response(payload))
    director = OllamaDirector('http://localhost:11434','test',mode='indexed')
    assert director.analyze(1,'A voice called, “Run!”','fantasy').scenes[0].segments[1].speaker == 'Narrator'
    assert director.analyze(1,'A voice called, “Run!”','fantasy',[{'subject':'Rowan','category':'appearance','content':'red hair'}]).scenes[0].segments[1].speaker == 'Rowan'


def test_indexed_director_does_not_assign_pronouns_as_character_names(monkeypatch):
    payload={'scenes':[{'index':0,'description':'Scene','visual_prompt':'Sky','segments':[{'index':0,'speaker':'She'}]}]}
    monkeypatch.setattr('backend.providers.director.bounded_post',lambda *args,**kwargs:fake_response(payload))
    result=OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,'“Run!” She said.','fantasy')
    assert result.scenes[0].segments[0].speaker=='Narrator'


def test_indexed_speaker_grounding_normalizes_unicode_and_reserved_narrator(monkeypatch):
    response={'speaker':'Élara'}
    def fake(*args,**kwargs):
        return fake_response({'scenes':[{'index':0,'description':'Scene','visual_prompt':'Sky','segments':[{'index':1,'speaker':response['speaker']}]}]})
    monkeypatch.setattr('backend.providers.director.bounded_post',fake)
    director=OllamaDirector('http://localhost:11434','test',mode='indexed')
    result=director.analyze(1,'E\u0301lara watched. “Run!”','fantasy')
    assert result.scenes[0].segments[1].speaker=='Élara'
    response['speaker']='Ｎａｒｒａｔｏｒ'
    result=director.analyze(1,'Ｎａｒｒａｔｏｒ watched. “Run!”','fantasy')
    assert result.scenes[0].segments[1].speaker=='Narrator'


def test_long_indexed_chapter_is_batched_and_source_is_preserved(monkeypatch):
    sent = []
    def post(url, **kwargs):
        scenes = json.loads(kwargs['json']['messages'][1]['content'])['scenes']
        sent.append(scenes)
        assert len(json.dumps(scenes, ensure_ascii=True)) <= MAX_INDEXED_REQUEST_CHARS + 2
        return fake_response({'scenes': [{'index': s['index'], 'description': 'Scene', 'visual_prompt': 'Sky'} for s in scenes]})
    monkeypatch.setattr('backend.providers.director.bounded_post', post)
    # Non-ASCII and escaped control characters exercise the actual JSON size.
    paragraphs = [('月\\' * 600) + f' end {i}.' for i in range(15)]
    result = OllamaDirector('http://localhost:11434', 'test', mode='indexed').analyze(1, '\n\n'.join(paragraphs), 'fantasy')
    assert len(sent) > 1
    assert [scene.segments[0].text for scene in result.scenes] == paragraphs
    assert sorted({scene['index'] for batch in sent for scene in batch}) == list(range(15))
    for index,paragraph in enumerate(paragraphs):
        excerpts=[segment['text'] for batch in sent for scene in batch if scene['index']==index for segment in scene['segments']]
        assert ''.join(excerpts)==paragraph


def test_model_cannot_annotate_another_batch(monkeypatch):
    def post(url, **kwargs):
        scenes = json.loads(kwargs['json']['messages'][1]['content'])['scenes']
        return fake_response({'scenes': [{'index': scenes[-1]['index'] + 1, 'description': 'Other', 'visual_prompt': 'Other'}]})
    monkeypatch.setattr('backend.providers.director.bounded_post', post)
    with pytest.raises(ValueError, match='scene index'):
        OllamaDirector('http://localhost:11434', 'test', mode='indexed').analyze(1, '\n\n'.join(['x' * 5000] * 5), 'fantasy')


def test_oversized_scene_uses_bounded_excerpts_without_changing_text(monkeypatch):
    source = 'A' * 200000
    excerpts=[]
    def post(url, **kwargs):
        scenes = json.loads(kwargs['json']['messages'][1]['content'])['scenes']
        assert len(scenes[0]['segments'][0]['text']) < len(source)
        excerpts.extend(segment['text'] for scene in scenes for segment in scene['segments'])
        return fake_response({'scenes': [{'index': 0, 'description': 'Scene', 'visual_prompt': 'Sky'}]})
    monkeypatch.setattr('backend.providers.director.bounded_post', post)
    plan = OllamaDirector('http://localhost:11434', 'test', mode='indexed').analyze(1, source, 'fantasy')
    assert plan.scenes[0].segments[0].text == source
    assert ''.join(excerpts)==source
def test_indexed_batches_respect_response_scene_limit():
    from types import SimpleNamespace
    from backend.providers.director import indexed_batches
    plan=SimpleNamespace(scenes=[SimpleNamespace(segments=[SimpleNamespace(kind='narration',text='x')]) for _ in range(205)])
    batches=list(indexed_batches(plan))
    assert [len(batch) for batch in batches]==[100,100,5]
    assert [scene['index'] for batch in batches for scene in batch]==list(range(205))

def test_indexed_batch_size_is_bounded_for_astral_unicode():
    from types import SimpleNamespace
    from backend.providers.director import indexed_batches, MAX_INDEXED_REQUEST_CHARS, MAX_INDEXED_SCENE_CHARS
    plan=SimpleNamespace(scenes=[SimpleNamespace(segments=[SimpleNamespace(kind='narration',text='🐉'*10000)])])
    batches=list(indexed_batches(plan))
    assert all(len(json.dumps(batch,ensure_ascii=True))<=MAX_INDEXED_REQUEST_CHARS for batch in batches)
    assert all(len(json.dumps(scene,ensure_ascii=True))<=MAX_INDEXED_SCENE_CHARS for batch in batches for scene in batch)
    assert ''.join(segment['text'] for batch in batches for scene in batch for segment in scene['segments'])=='🐉'*10000


def test_dialogue_dense_scene_sends_all_segments_across_bounded_batches(monkeypatch):
    sent = []
    def post(url, **kwargs):
        scenes = json.loads(kwargs['json']['messages'][1]['content'])['scenes']
        assert len(json.dumps(scenes, ensure_ascii=True)) <= MAX_INDEXED_REQUEST_CHARS
        sent.extend(scenes[0]['segments'])
        return fake_response({'scenes': [{'index': scene['index'], 'description': 'Scene',
            'visual_prompt': 'Sky', 'segments': [{'index': segment['index'], 'emotion': 'fear'}
                                                  for segment in scene['segments']]} for scene in scenes]})
    monkeypatch.setattr('backend.providers.director.bounded_post', post)
    source = ' '.join(f'“Line {i}.”' for i in range(300))
    result = OllamaDirector('http://localhost:11434', 'test', mode='indexed').analyze(1, source, 'fantasy')
    segments = result.scenes[0].segments
    assert len(sent) == len(segments) == 300
    assert [item['index'] for item in sent] == list(range(300))
    assert all(segment.emotion == 'fear' for segment in segments)
    assert [segment.text for segment in segments] == [f'Line {i}.' for i in range(300)]


def test_missing_later_chunk_is_rejected(monkeypatch):
    calls = 0
    def post(url, **kwargs):
        nonlocal calls
        calls += 1
        scenes = json.loads(kwargs['json']['messages'][1]['content'])['scenes']
        if calls > 1:
            return fake_response({'scenes': []})
        return fake_response({'scenes': [{'index': scene['index'], 'description': 'Scene', 'visual_prompt': 'Sky'} for scene in scenes]})
    monkeypatch.setattr('backend.providers.director.bounded_post', post)
    with pytest.raises(ValueError):
        OllamaDirector('http://localhost:11434', 'test', mode='indexed').analyze(1, ' '.join('“Line.”' for _ in range(300)), 'fantasy')
    assert calls > 1


def test_model_inferred_speaker_is_marked_for_review(monkeypatch):
    payload = {'scenes': [{'index': 0, 'description': 'Scene', 'visual_prompt': 'Sky',
                           'segments': [{'index': 1, 'speaker': 'Rowan'}]}]}
    monkeypatch.setattr('backend.providers.director.bounded_post', lambda *args, **kwargs: fake_response(payload))
    director = OllamaDirector('http://localhost:11434', 'test', mode='indexed')
    plan = director.analyze(1, 'Rowan watched. “Run!”', 'fantasy')
    assert plan.scenes[0].segments[1].speaker == 'Rowan'
    assert plan.scenes[0].segments[1].speaker_needs_review is True
    round_trip = type(plan).model_validate_json(plan.model_dump_json())
    assert round_trip.scenes[0].segments[1].speaker_needs_review is True
    explicit = director.analyze(1, 'Rowan said, “Run!”', 'fantasy')
    assert explicit.scenes[0].segments[1].speaker_needs_review is False


def test_indexed_director_tracks_scene_local_silent_characters_without_inventing_names(monkeypatch):
    def post(url, **kwargs):
        scenes = json.loads(kwargs['json']['messages'][1]['content'])['scenes']
        return fake_response({'scenes': [{'index': scene['index'], 'description':'Scene', 'visual_prompt':'Sky',
            'characters':['Mira', 'Rowan', 'Imaginary', 'Narrator', 'she']} for scene in scenes]})
    monkeypatch.setattr('backend.providers.director.bounded_post', post)
    director = OllamaDirector('http://localhost:11434', 'test', mode='indexed')
    plan = director.analyze(1, 'Mira watched the gate.\n\nRowan climbed the wall.', 'fantasy')
    assert plan.scenes[0].characters == ['Mira']
    assert plan.scenes[1].characters == ['Rowan']
    assert plan.scenes[0].segments[0].text == 'Mira watched the gate.'


def test_scene_character_annotations_reject_excessive_or_oversized_names():
    from backend.providers.director import IndexedAnnotations
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        IndexedAnnotations.model_validate({'scenes':[{'index':0,'description':'Scene','visual_prompt':'Sky','characters':['X'*201]}]})
    with pytest.raises(ValidationError):
        IndexedAnnotations.model_validate({'scenes':[{'index':0,'description':'Scene','visual_prompt':'Sky','characters':['Mira']*51}]})


def test_indexed_silent_character_reaches_persisted_novel_library(client, monkeypatch):
    from backend.api import main
    def post(url, **kwargs):
        scenes = json.loads(kwargs['json']['messages'][1]['content'])['scenes']
        return fake_response({'scenes':[{'index':scene['index'],'description':'A gate','visual_prompt':'A gate',
                                        'characters':['Mira','Invented']} for scene in scenes]})
    monkeypatch.setattr('backend.providers.director.bounded_post', post)
    monkeypatch.setattr(main, 'configured_director', lambda *args: OllamaDirector('http://localhost:11434','fixture',mode='indexed'))
    novel = client.post('/api/novels',json={'title':'Silent character fixture'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'Mira watched the gate.'}).json()
    response = client.post(f"/api/chapters/{chapter['id']}/analyze")
    assert response.status_code == 200, response.text
    assert response.json()['scenes'][0]['characters'] == ['Mira']
    assert [item['name'] for item in client.get(f"/api/novels/{novel['id']}/characters").json()] == ['Mira']


def test_full_director_accepts_unspoken_quote_delimiters_but_rejects_changed_punctuation(monkeypatch):
    from backend.schemas import Plan, Scene, Segment
    plan=Plan(scenes=[Scene(id='scene-1',chapter_id=7,description='Gate',visual_prompt='Gate',segments=[
        Segment(kind='narration',speaker='Narrator',text='Mira said,'),
        Segment(kind='dialogue',speaker='Mira',text='Run.')])])
    monkeypatch.setattr('backend.providers.director.bounded_post',lambda *args,**kwargs:fake_response(plan.model_dump(mode='json')))
    director=OllamaDirector('http://localhost:11434','fixture',mode='full')
    result=director.analyze(7,'Mira said, “Run.”','fantasy')
    assert result.scenes[0].segments[1].text=='Run.'
    assert result.scenes[0].segments[1].speaker_needs_review is True
    plan.scenes[0].segments[1].text='Run!'
    with pytest.raises(ValueError,match='changed or omitted'):
        director.analyze(7,'Mira said, “Run.”','fantasy')


def test_indexed_model_thought_attribution_is_grounded_and_marked_for_review(monkeypatch):
    def response(speaker):
        return fake_response({'scenes':[{'index':0,'description':'Mira considers escape','visual_prompt':'A tower',
            'segments':[{'index':0,'kind':'thought','speaker':speaker,'emotion':'fear'}]}]})
    monkeypatch.setattr('backend.providers.director.bounded_post',lambda *args,**kwargs:response('Mira'))
    source='Mira wondered whether she could escape.'
    segment=OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,source,'fantasy').scenes[0].segments[0]
    assert (segment.kind,segment.speaker,segment.text,segment.speaker_needs_review)==('thought','Mira',source,True)
    monkeypatch.setattr('backend.providers.director.bounded_post',lambda *args,**kwargs:response('Kora'))
    segment=OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,source,'fantasy').scenes[0].segments[0]
    assert segment.kind=='thought' and segment.speaker=='Narrator' and segment.speaker_needs_review


def test_indexed_model_cannot_override_conflicting_explicit_thought_tags(monkeypatch):
    payload={'scenes':[{'index':0,'description':'Conflicting tags','visual_prompt':'A scene',
        'segments':[{'index':1,'kind':'thought','speaker':'Mira'}]}]}
    monkeypatch.setattr('backend.providers.director.bounded_post',lambda *args,**kwargs:fake_response(payload))
    plan=OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,'Mira thought, “Run,” Kora thought.','fantasy')
    thought=next(item for item in plan.scenes[0].segments if item.kind=='thought')
    assert thought.speaker=='Narrator'


def test_long_segment_all_excerpts_reach_director_without_rewriting(monkeypatch):
    sent=[]
    def post(url, **kwargs):
        scenes=json.loads(kwargs['json']['messages'][1]['content'])['scenes']
        assert len(json.dumps(scenes,ensure_ascii=True))<=MAX_INDEXED_REQUEST_CHARS
        for scene in scenes:
            assert len(json.dumps(scene,ensure_ascii=True))<=MAX_INDEXED_SCENE_CHARS
            sent.extend(scene['segments'])
        return fake_response({'scenes':[{'index':scene['index'],'description':'Scene','visual_prompt':'Sky',
            'segments':[{'index':segment['index'],'emotion':'fear'} for segment in scene['segments']]} for scene in scenes]})
    from backend.providers.director import MAX_INDEXED_SCENE_CHARS
    monkeypatch.setattr('backend.providers.director.bounded_post',post)
    source=' '.join(['The dragon crossed the valley.']*100)+' Rowan watched the stars.'
    plan=OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,source,'fantasy')
    assert len(sent)>1 and all(item['index']==0 for item in sent)
    assert ''.join(item['text'] for item in sent)==source
    assert [item['part'] for item in sent]==list(range(1,len(sent)+1))
    assert all(item['parts']==len(sent) for item in sent)
    assert plan.scenes[0].segments[0].text==source
    assert plan.scenes[0].segments[0].emotion=='fear'


def test_disagreeing_excerpt_speakers_require_review(monkeypatch):
    count=0
    def post(url, **kwargs):
        nonlocal count
        scenes=json.loads(kwargs['json']['messages'][1]['content'])['scenes'];count+=1
        return fake_response({'scenes':[{'index':scene['index'],'description':'Scene','visual_prompt':'Sky',
            'segments':[{'index':segment['index'],'speaker':'Rowan' if count==1 else 'Mira','emotion':'neutral'}
                        for segment in scene['segments']]} for scene in scenes]})
    monkeypatch.setattr('backend.providers.director.bounded_post',post)
    source='Rowan and Mira stood together. “'+('Listen carefully, '*150)+'”'
    plan=OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,source,'fantasy')
    dialogue=next(segment for segment in plan.scenes[0].segments if segment.kind=='dialogue')
    assert dialogue.speaker_needs_review
    assert dialogue.speaker in ('Rowan','Mira')


def test_omitted_segment_or_excerpt_is_retained_and_marked_for_review(monkeypatch):
    calls=0
    def post(url,**kwargs):
        nonlocal calls
        calls+=1
        scenes=json.loads(kwargs['json']['messages'][1]['content'])['scenes']
        return fake_response({'scenes':[{'index':scene['index'],'description':'Scene','visual_prompt':'Sky',
            'segments':[{'index':segment['index'],'emotion':'fear'} for segment in scene['segments']] if calls==1 else []}
            for scene in scenes]})
    monkeypatch.setattr('backend.providers.director.bounded_post',post)
    source='The sentinel watched. '*150
    result=OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,source,'fantasy')
    segment=result.scenes[0].segments[0]
    assert calls>1 and segment.text==source.strip()
    assert segment.director_needs_review is True and segment.emotion=='fear'
    assert Plan.model_validate(result.model_dump()).scenes[0].segments[0].director_needs_review is True


def test_dash_dialogue_is_reviewable_and_retains_source(monkeypatch):
    def response(speaker):
        return fake_response({'scenes':[{'index':0,'description':'Warning','visual_prompt':'A gate',
            'segments':[{'index':0,'kind':'dialogue','speaker':speaker,'emotion':'fear'}]}]})
    monkeypatch.setattr('backend.providers.director.bounded_post',lambda *args,**kwargs:response('Mira'))
    source='— Run to the gate, Mira shouted.'
    plan=OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,source,'fantasy')
    segment=plan.scenes[0].segments[0]
    assert (segment.kind,segment.speaker,segment.text,segment.speaker_needs_review)==('dialogue','Mira',source,True)
    # An invented speaker is never accepted, even when the model identifies speech.
    monkeypatch.setattr('backend.providers.director.bounded_post',lambda *args,**kwargs:response('Kora'))
    segment=OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,source,'fantasy').scenes[0].segments[0]
    assert segment.kind=='dialogue' and segment.speaker=='Narrator' and segment.speaker_needs_review
    # Model claims alone cannot reclassify ordinary narration without a dash.
    segment=OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,'Mira ran to the gate.','fantasy').scenes[0].segments[0]
    assert segment.kind=='narration' and segment.speaker=='Narrator'


def test_director_continuity_suggestions_require_unique_exact_grounded_evidence(monkeypatch):
    source='Mira wore a blue cloak. A bell rang. A bell rang.'
    def post(url,**kwargs):
        return fake_response({'scenes':[{'index':0,'description':'A gate','visual_prompt':'A gate',
            'segments':[{'index':0}], 'facts':[
                {'category':'clothing','subject':'Mira','content':'blue cloak','excerpt':'Mira wore a blue cloak'},
                {'category':'event','subject':'Mira','content':'imagined','excerpt':'A dragon appeared'},
                {'category':'event','subject':'Mira','content':'bell','excerpt':'A bell rang'},
                {'category':'character','subject':'Kora','content':'invented','excerpt':'Mira wore a blue cloak'},
                {'category':'unsupported','subject':'Mira','content':'invalid category','excerpt':'Mira wore a blue cloak'},
                {'category':'event','subject':'Mira','content':'missing excerpt'}]}]})
    monkeypatch.setattr('backend.providers.director.bounded_post',post)
    director=OllamaDirector('http://localhost:11434','test',mode='indexed')
    plan=director.analyze(1,source,'fantasy')
    assert plan.scenes[0].segments[0].text==source
    assert len(director.generated_facts)==1
    fact=director.generated_facts[0]
    assert fact['subject']=='Mira' and fact['content']=='blue cloak'
    assert source[fact['source_start']:fact['source_end']]==fact['excerpt']


def test_local_director_proposals_require_review_and_respect_chapter_timeline(client,monkeypatch):
    from backend.api import main
    source='Mira wore a blue cloak.'
    def post(url,**kwargs):
        scenes=json.loads(kwargs['json']['messages'][1]['content'])['scenes']
        return fake_response({'scenes':[{'index':scene['index'],'description':'Scene','visual_prompt':'Cloak',
            'segments':[{'index':segment['index']} for segment in scene['segments']],
            'facts':[{'category':'clothing','subject':'Mira','content':'blue cloak','excerpt':source}]} for scene in scenes]})
    monkeypatch.setattr('backend.providers.director.bounded_post',post)
    monkeypatch.setattr(main,'configured_director',lambda *args,**kwargs:OllamaDirector('http://localhost:11434','test',mode='indexed'))
    novel=client.post('/api/novels',json={'title':'Source-linked director suggestions'}).json()
    early=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'Mira arrived.'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':3,'title':'Three','text':source}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    proposals=client.get(f"/api/chapters/{chapter['id']}/continuity-proposals").json()
    assert len(proposals)==1 and proposals[0]['status']=='pending'
    fact=proposals[0]['data'];assert fact['start_chapter']==3 and fact['excerpt']==source
    assert client.get(f"/api/novels/{novel['id']}/story-facts").json()==[]
    accepted=client.post(f"/api/continuity-proposals/{proposals[0]['id']}/accept",json=fact)
    assert accepted.status_code==200,accepted.text
    assert client.get(f"/api/chapters/{early['id']}/story-context").json()==[]
    assert any(item['content']=='blue cloak' for item in client.get(f"/api/chapters/{chapter['id']}/story-context").json())


def test_director_cannot_attach_evidence_from_another_scene(monkeypatch):
    source='Mira carried a lantern.\n\nMira wore a silver cloak.'
    def post(url,**kwargs):
        scenes=json.loads(kwargs['json']['messages'][1]['content'])['scenes']
        return fake_response({'scenes':[{'index':scene['index'],'description':'Scene','visual_prompt':'Sky',
            'segments':[{'index':segment['index']} for segment in scene['segments']],
            'facts':[{'category':'clothing','subject':'Mira','content':'silver cloak','excerpt':'Mira wore a silver cloak.'}] if scene['index']==0 else []} for scene in scenes]})
    monkeypatch.setattr('backend.providers.director.bounded_post',post)
    director=OllamaDirector('http://localhost:11434','test',mode='indexed');director.analyze(1,source,'fantasy')
    assert director.generated_facts==[]


def test_indexed_director_can_revise_a_review_flagged_continuation(monkeypatch):
    payload={'scenes':[{'index':0,'description':'Scene','visual_prompt':'Sky',
                        'segments':[{'index':2,'speaker':'Rowan'}]}]}
    monkeypatch.setattr('backend.providers.director.bounded_post',lambda *args,**kwargs:fake_response(payload))
    source='“Go,” Mira said. She pushed Rowan. “Wait!”'
    plan=OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,source,'fantasy')
    continuation=plan.scenes[0].segments[2]
    assert continuation.text=='Wait!' and continuation.speaker=='Rowan' and continuation.speaker_needs_review
