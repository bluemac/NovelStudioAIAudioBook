"""Local reference analysis contract tests; no model or network execution."""
import io
import json
from PIL import Image
from backend.services import reference_vision


def png_bytes():
    out=io.BytesIO();Image.new('RGB',(16,12),(80,100,120)).save(out,format='PNG');return out.getvalue()


def test_ollama_vision_request_and_schema_are_validated(tmp_path,monkeypatch):
    path=tmp_path/'image.png';path.write_bytes(png_bytes());calls=[]
    class Response:
        def raise_for_status(self):pass
        def json(self):return {'message':{'content':json.dumps({'label':'portrait','angle':'front','expression':'calm','pose':'standing'})}}
    def post(url,**kwargs):calls.append((url,kwargs));return Response()
    monkeypatch.setattr(reference_vision,'bounded_post',post)
    result=reference_vision.analyze_reference_image(path,{'ollama_url':'http://localhost:11434','vision_model':'vision-test'})
    assert result.angle=='front' and result.label=='portrait'
    url,options=calls[0];assert url=='http://localhost:11434/api/chat' and options['trust_env'] is False
    payload=options['json'];assert payload['model']=='vision-test' and payload['stream'] is False
    assert payload['messages'][0]['images'] and payload['format']['type']=='object'
    assert 'enum' in payload['format']['properties']['angle'] and '0.0' not in payload['format']['properties']['angle']['enum']
    assert payload['keep_alive']==0 and payload['options']['num_thread']==2 and options['timeout']==90


def test_reference_analysis_returns_suggestions_without_modifying_reference(client,monkeypatch):
    novel=client.post('/api/novels',json={'title':'Reference analysis'}).json()['id']
    character=client.post(f'/api/novels/{novel}/characters',json={'name':'Ari'}).json()['id']
    image=client.post(f'/api/novels/{novel}/images',data={'name':'Portrait'},files={'file':('portrait.png',png_bytes(),'image/png')}).json()['id']
    ref=client.post(f'/api/characters/{character}/references',json={'image_asset_id':image}).json()
    monkeypatch.setattr(reference_vision,'analyze_reference_image',lambda *_:reference_vision.ReferenceImageAnalysis(label='Portrait',angle='front',expression='calm',pose='standing'))
    url=f"/api/characters/{character}/references/{ref['id']}/analyze-image"
    response=client.post(url)
    assert response.status_code==200 and response.json()['angle']=='front'
    saved=client.get(f'/api/characters/{character}/references').json()[0]
    assert saved['angle']=='' and saved['approved']==0 and saved['revision']==ref['revision']
    assert client.post(f"/api/characters/999999/references/{ref['id']}/analyze-image").status_code==404


def test_vision_rejects_cloud_model_and_untrusted_local_endpoint(tmp_path,monkeypatch):
    import pytest
    path=tmp_path/'image.png';path.write_bytes(png_bytes())
    monkeypatch.setattr(reference_vision,'bounded_post',lambda *args,**kwargs:pytest.fail('must not make a provider request'))
    with pytest.raises(ValueError,match='local'):
        reference_vision.analyze_reference_image(path,{'vision_model':'example:cloud'})
    with pytest.raises(ValueError,match='local'):
        reference_vision.analyze_reference_image(path,{'ollama_url':'http://example.com'})


def test_only_one_local_vision_analysis_runs_at_a_time(tmp_path,monkeypatch):
    import pytest
    path=tmp_path/'image.png';path.write_bytes(png_bytes())
    monkeypatch.setattr(reference_vision,'bounded_post',lambda *args,**kwargs:pytest.fail('a second request must not reach Ollama'))
    assert reference_vision._VISION_LOCK.acquire(blocking=False)
    try:
        with pytest.raises(reference_vision.VisionBusyError):reference_vision.analyze_reference_image(path,{})
    finally:reference_vision._VISION_LOCK.release()


def test_numeric_or_entirely_unclear_vision_output_is_rejected(tmp_path,monkeypatch):
    import pytest
    path=tmp_path/'image.png';path.write_bytes(png_bytes())
    class Response:
        content={}
        def raise_for_status(self):pass
        def json(self):return {'message':{'content':json.dumps(self.content)}}
    response=Response();monkeypatch.setattr(reference_vision,'bounded_post',lambda *args,**kwargs:response)
    response.content={'label':'unclear','angle':'0.0','expression':'unclear','pose':'0.0'}
    with pytest.raises(ValueError,match='unusable'):reference_vision.analyze_reference_image(path,{})
    response.content={'label':'unclear','angle':'unclear','expression':'unclear','pose':'unclear'}
    with pytest.raises(ValueError,match='could not describe'):reference_vision.analyze_reference_image(path,{})
