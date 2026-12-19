import json
import httpx
import pytest
from backend.providers.director import OllamaDirector


def fake_response(payload):
    return httpx.Response(200, json={'message':{'content':json.dumps(payload)}}, request=httpx.Request('POST', 'http://localhost/api/chat'))


def test_indexed_director_preserves_source_text_and_applies_annotations(monkeypatch):
    def post(url, **kwargs):
        assert kwargs['trust_env'] is False
        data = json.loads(kwargs['json']['messages'][1]['content'])
        assert data['scenes'][0]['segments'][0]['text'] == 'Do not alter me.'
        return fake_response({'scenes':[{'index':0,'description':'Lantern','visual_prompt':'A blue lantern','segments':[{'index':0,'speaker':'Mira','emotion':'fear'}]}]})
    monkeypatch.setattr(httpx, 'post', post)
    plan = OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(7,'Do not alter me.','fantasy')
    assert plan.scenes[0].segments[0].text == 'Do not alter me.'
    assert plan.scenes[0].segments[0].speaker == 'Mira'
    assert plan.scenes[0].visual_prompt == 'fantasy, A blue lantern'
    assert plan.scenes[0].chapter_id == 7


@pytest.mark.parametrize('annotations', [
    {'scenes':[{'index':1,'description':'Bad','visual_prompt':'Bad'}]},
    {'scenes':[{'index':0,'description':'Bad','visual_prompt':'Bad','segments':[{'index':3,'speaker':'Mira'}]}]},
    {'scenes':[{'index':0,'description':'One','visual_prompt':'A'},{'index':0,'description':'Two','visual_prompt':'B'}]},
])
def test_indexed_director_rejects_invalid_indices(monkeypatch, annotations):
    monkeypatch.setattr(httpx, 'post', lambda *args, **kwargs: fake_response(annotations))
    with pytest.raises(ValueError):
        OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,'A lantern glowed.','fantasy')


def test_indexed_director_rejects_missing_scenes(monkeypatch):
    monkeypatch.setattr(httpx, 'post', lambda *args, **kwargs: fake_response({'scenes':[{'index':0,'description':'One','visual_prompt':'A'}]}))
    with pytest.raises(ValueError, match='omitted'):
        OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,'First scene.\n\nSecond scene.','fantasy')


def test_indexed_director_retains_active_continuity(monkeypatch):
    monkeypatch.setattr(httpx, 'post', lambda *args, **kwargs: fake_response({'scenes':[{'index':0,'description':'Mira','visual_prompt':'A hero'}]}))
    context = [{'category':'appearance','subject':'Mira','content':'silver hair'}]
    result = OllamaDirector('http://localhost:11434','test',mode='indexed').analyze(1,'Mira arrived.','fantasy',context)
    assert 'Mira: silver hair' in result.scenes[0].visual_prompt


def test_uncertain_model_does_not_erase_explicit_source_attribution(monkeypatch):
    payload = {'scenes':[{'index':0,'description':'Mira','visual_prompt':'A hero','segments':[{'index':0,'speaker':'Narrator'}]}]}
    monkeypatch.setattr(httpx, 'post', lambda *args, **kwargs: fake_response(payload))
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
