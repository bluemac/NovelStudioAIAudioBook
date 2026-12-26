"""Provider selection is persistent, non-secret, local-only and snapshotted."""
from backend.database.db import Session
from backend.models import Job
from backend.providers.image import ImageSettings


def test_preferences_apply_to_future_jobs_without_exposing_credentials(client,monkeypatch):
    monkeypatch.setenv('IMAGE_PROVIDER','mock')
    monkeypatch.setenv('COMFYUI_URL','http://localhost:8188')
    monkeypatch.setenv('COMFYUI_CHECKPOINT','safe-model.safetensors')
    monkeypatch.setenv('OPENAI_API_KEY','private-test-key')
    endpoint='/api/providers/preferences'
    try:
        assert client.put(endpoint,json={'director':'mock','voice':'system','image':'mock'}).status_code==200
        novel=client.post('/api/novels',json={'title':'Provider choices'}).json()
        chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon woke.'}).json()
        base=f"/api/chapters/{chapter['id']}"
        assert client.post(base+'/analyze').status_code==200
        first=client.post(base+'/jobs',json={'max_images':1});assert first.status_code==202,first.text
        assert client.post(f"/api/jobs/{first.json()['id']}/cancel").status_code==200
        change=client.put(endpoint,json={'director':'mock','voice':'system','image':'comfyui'})
        assert change.status_code==200 and change.json()['image']=='comfyui'
        assert client.get('/api/health').json()['providers']['image']=='comfyui'
        assert client.get('/api/providers/capabilities').json()['image_provider']=='comfyui'
        second=client.post(base+'/jobs',json={'max_images':1});assert second.status_code==202,second.text
        with Session() as db:
            assert ImageSettings.model_validate_json(db.get(Job,first.json()['id']).image_config).provider=='mock'
            assert ImageSettings.model_validate_json(db.get(Job,second.json()['id']).image_config).provider=='comfyui'
        assert 'private-test-key' not in change.text+client.get(endpoint).text+client.get('/api/health').text
        assert client.put(endpoint,json={'image':'openai'}).status_code==400
        assert client.post(f"/api/jobs/{second.json()['id']}/cancel").status_code==200
    finally:
        assert client.put(endpoint,json={'director':None,'voice':None,'image':None}).status_code==200


def test_unconfigured_choice_is_rejected_without_changing_saved_preferences(client,monkeypatch):
    monkeypatch.delenv('OLLAMA_MODEL',raising=False)
    endpoint='/api/providers/preferences'
    assert client.put(endpoint,json={'director':'mock','voice':'system','image':'mock'}).status_code==200
    try:
        response=client.put(endpoint,json={'director':'ollama','voice':'system','image':'mock'})
        assert response.status_code==400
        assert client.get(endpoint).json()['director']=='mock'
    finally:
        assert client.put(endpoint,json={'director':None,'voice':None,'image':None}).status_code==200

def test_local_settings_are_validated_and_snapshotted_without_echoing_secrets(client,monkeypatch):
    monkeypatch.setenv('IMAGE_PROVIDER','mock')
    endpoint='/api/providers/preferences'
    settings={'director':'mock','voice':'system','image':'comfyui','local_config':{
        'comfyui_url':'http://localhost:8188','comfyui_checkpoint':'first.safetensors','comfyui_model_revision':'v1'}}
    try:
        response=client.put(endpoint,json=settings)
        assert response.status_code==200,response.text
        assert response.json()['local_config']['comfyui_checkpoint']=='first.safetensors'
        assert client.get(endpoint).json()['local_config']['comfyui_model_revision']=='v1'
        invalid=client.put(endpoint,json={**settings,'local_config':{'comfyui_url':'http://user:private-password@localhost'}})
        assert invalid.status_code==422 and 'private-password' not in invalid.text
        unexpected=client.put(endpoint,json={**settings,'api_key':'private-key'})
        assert unexpected.status_code==422 and 'private-key' not in unexpected.text
        assert client.get(endpoint).json()['local_config']['comfyui_checkpoint']=='first.safetensors'
        novel=client.post('/api/novels',json={'title':'Saved local settings'}).json()
        chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon woke.'}).json()
        base=f"/api/chapters/{chapter['id']}";assert client.post(base+'/analyze').status_code==200
        first=client.post(base+'/jobs',json={'max_images':1});assert first.status_code==202,first.text
        assert client.post(f"/api/jobs/{first.json()['id']}/cancel").status_code==200
        settings['local_config']['comfyui_checkpoint']='second.safetensors'
        assert client.put(endpoint,json=settings).status_code==200
        with Session() as db:
            saved=ImageSettings.model_validate_json(db.get(Job,first.json()['id']).image_config)
            assert saved.checkpoint=='first.safetensors' and saved.model_revision=='v1'
    finally:
        assert client.put(endpoint,json={'director':None,'voice':None,'image':None}).status_code==200


def test_video_lip_and_sound_settings_are_available_without_network(client,monkeypatch):
    import httpx
    from backend.api import main as api
    monkeypatch.setattr(httpx,'get',lambda *a,**kw: (_ for _ in ()).throw(AssertionError('unexpected network')))
    settings={'director':'mock','voice':'system','image':'mock','video':'local_http','lip_sync':'local_http','local_config':{
        'video_local_url':'http://localhost:8189','video_local_model_revision':'v1',
        'lip_sync_local_url':'http://localhost:8190','lip_sync_model_revision':'l1',
        'sound_local_url':'http://localhost:8191','sound_local_model_revision':'s1'}}
    try:
        response=client.put('/api/providers/preferences',json=settings)
        assert response.status_code==200,response.text
        assert client.get('/api/video/capabilities').json()['cinematic']['available'] is True
        assert client.get('/api/video/capabilities').json()['lip_sync']['available'] is True
        assert client.get('/api/sound-provider').json()['available'] is True
        novel=client.post('/api/novels',json={'title':'Changed video configuration'}).json()
        captured=[]
        def fake_generate(novel_id,recipe,scope,check):
            captured.append(recipe);return 'sounds/simulated.wav'
        monkeypatch.setattr(api,'generate_cached',fake_generate)
        sound=client.post(f"/api/novels/{novel['id']}/sounds/generate-local",json={'name':'Rain','prompt':'rain','duration':1,'seed':1})
        assert sound.status_code==201,sound.text
        assert captured[0].url=='http://localhost:8191' and captured[0].model_revision=='s1'
        chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon woke.'}).json()
        base=f"/api/chapters/{chapter['id']}";assert client.post(base+'/analyze').status_code==200
        estimate=client.post(base+'/animation-estimate',json={'mode':'full','max_seconds':4,'expected_plan_revision':1}).json()
        settings['local_config']['video_local_model_revision']='v2'
        assert client.put('/api/providers/preferences',json=settings).status_code==200
        result=client.post(base+'/jobs',json={'animation_mode':'full','max_animated_seconds':4,'expected_plan_revision':1,'animation_estimate_token':estimate['estimate_token']})
        assert result.status_code==409
    finally:
        assert client.put('/api/providers/preferences',json={}).status_code==200


def test_piper_mapping_from_settings_is_validated_and_snapshotted(client,monkeypatch,tmp_path):
    from backend.providers import media
    from backend.providers.voice import VoiceSettings
    executable=tmp_path/'piper';executable.write_bytes(b'fake executable');executable.chmod(0o755)
    monkeypatch.setenv('PIPER_EXECUTABLE',str(executable));monkeypatch.setenv('PIPER_MODEL_DIR',str(tmp_path))
    monkeypatch.delenv('PIPER_VOICE_MAP',raising=False)
    mapping={}
    for index,voice in enumerate(media.VOICES):
        name=f'voice-{index}.onnx';(tmp_path/name).write_bytes(f'model-{index}'.encode());(tmp_path/(name+'.json')).write_text('{}');mapping[voice]=name
    settings={'director':'mock','image':'mock','voice':'piper','local_config':{'piper_voice_map':mapping,'piper_engine_revision':'test-revision'}}
    try:
        assert client.put('/api/providers/preferences',json=settings).status_code==200
        invalid={**mapping,'en-us':'../escape.onnx'}
        assert client.put('/api/providers/preferences',json={**settings,'local_config':{'piper_voice_map':invalid}}).status_code==422
        novel=client.post('/api/novels',json={'title':'Piper settings'}).json()
        chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon woke.'}).json()
        base=f"/api/chapters/{chapter['id']}";assert client.post(base+'/analyze').status_code==200
        response=client.post(base+'/jobs',json={'max_images':1});assert response.status_code==202,response.text
        with Session() as db:
            voice=VoiceSettings.model_validate_json(db.get(Job,response.json()['id']).voice_config)
            assert voice.provider=='piper' and voice.piper_engine_revision=='test-revision'
            assert voice.piper_models['en-us']['path'].endswith('voice-0.onnx')
        assert client.post(f"/api/jobs/{response.json()['id']}/cancel").status_code==200
    finally:
        assert client.put('/api/providers/preferences',json={}).status_code==200


def test_runpod_nonsecret_settings_are_persistent_and_bound_to_quotes_and_jobs(client,monkeypatch):
    import json
    from uuid import uuid4
    from backend.database.db import Session
    from backend.models import Job
    for key,value in {'NOVELSTUDIO_ENABLE_PAID_GENERATION':'true','RUNPOD_API_KEY':'fixture-secret-not-for-ui',
        'MONTHLY_BUDGET_USD':'100','RUNPOD_IMAGE_MAX_COST_USD':'0.05',
        'RUNPOD_DIRECTOR_MAX_TOKENS':'512','RUNPOD_DIRECTOR_INPUT_USD_PER_MILLION_TOKENS':'1',
        'RUNPOD_DIRECTOR_OUTPUT_USD_PER_MILLION_TOKENS':'2'}.items():monkeypatch.setenv(key,value)
    for key in ('RUNPOD_ENDPOINT_ID','RUNPOD_CHECKPOINT','RUNPOD_DIRECTOR_ENDPOINT_ID','RUNPOD_DIRECTOR_MODEL'):
        monkeypatch.delenv(key,raising=False)
    endpoint='/api/providers/preferences'
    config={'runpod_image_endpoint_id':'image-one','runpod_image_checkpoint':'model-a.safetensors',
            'runpod_image_model_revision':'v1','runpod_director_endpoint_id':'director-one','runpod_director_model':'model/a'}
    settings={'director':'mock','voice':'system','image':'runpod','local_config':config}
    try:
        response=client.put(endpoint,json=settings);assert response.status_code==200,response.text
        assert response.json()['local_config']['runpod_image_endpoint_id']=='image-one'
        assert 'fixture-secret-not-for-ui' not in client.get(endpoint).text
        secret='rpa_private_fixture'
        rejected=client.put(endpoint,json={**settings,'local_config':{**config,'runpod_image_endpoint_id':secret}})
        assert rejected.status_code==422 and secret not in rejected.text
        embedded='Bearer rpa_private_fixture_123456'
        rejected=client.put(endpoint,json={**settings,'local_config':{**config,'runpod_director_model':embedded}})
        assert rejected.status_code==422 and embedded not in rejected.text
        assert client.get(endpoint).json()['local_config']['runpod_image_endpoint_id']=='image-one'
        novel=client.post('/api/novels',json={'title':'RunPod configured endpoints'}).json()
        chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A lantern glows.'}).json()
        base=f"/api/chapters/{chapter['id']}";assert client.post(base+'/analyze').status_code==200
        first=client.get(base+'/estimate').json()
        created=client.post(base+'/jobs',headers={'Idempotency-Key':str(uuid4())},json={'paid_confirmed':True,'max_cost':'1',
            'approved_estimate_token':first['estimate_token'],'expected_plan_revision':first['plan_revision']})
        assert created.status_code==202,created.text
        with Session() as db: assert json.loads(db.get(Job,created.json()['id']).image_config)['runpod_endpoint_id']=='image-one'
        config['runpod_image_endpoint_id']='image-two'
        assert client.put(endpoint,json=settings).status_code==200
        second=client.get(base+'/estimate').json();assert second['estimate_token']!=first['estimate_token']
        with Session() as db: assert json.loads(db.get(Job,created.json()['id']).image_config)['runpod_endpoint_id']=='image-one'
        assert client.post(f"/api/jobs/{created.json()['id']}/cancel").status_code==200
        settings['director']='runpod';assert client.put(endpoint,json=settings).status_code==200
        first_director=client.get(base+'/paid-analysis/estimate').json()
        config['runpod_director_endpoint_id']='director-two';assert client.put(endpoint,json=settings).status_code==200
        second_director=client.get(base+'/paid-analysis/estimate').json()
        assert first_director['estimate_token']!=second_director['estimate_token']
    finally:
        assert client.put(endpoint,json={}).status_code==200
