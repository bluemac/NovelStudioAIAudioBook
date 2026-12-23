"""User estimates are non-binding; no provider or media process is started."""


def test_planning_rates_and_quantities_are_explicit_not_charges(client):
    endpoint='/api/pricing/planning-rates'
    rates={'llm_per_1000_tokens':'0.010000','voice_per_1000_characters':'0.002000',
           'image_per_image':'0.050000','video_per_second':'0.200000','sound_per_second':'0.030000'}
    try:
        saved=client.put(endpoint,json=rates);assert saved.status_code==200,saved.text
        assert client.get(endpoint).json()['image_per_image']=='0.050000'
        invalid=client.put(endpoint,json={**rates,'image_per_image':'-1'})
        assert invalid.status_code==422
        assert client.put(endpoint,json={**rates,'video_per_second':'NaN'}).status_code==422
        assert client.put(endpoint,json={**rates,'sound_per_second':'10000.000001'}).status_code==422
        secret=client.put(endpoint,json={**rates,'api_key':'private-value'})
        assert secret.status_code==422 and 'private-value' not in secret.text
        novel=client.post('/api/novels',json={'title':'Planning estimates'}).json()
        chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'One','text':'A dragon woke.'}).json()
        base=f"/api/chapters/{chapter['id']}";assert client.post(base+'/analyze').status_code==200
        incomplete=client.get(base+'/estimate').json()
        assert incomplete['total_estimate_complete'] is False
        assert incomplete['category_estimates']['language_model']['estimated_micros'] is None
        result=client.get(base+'/estimate',params={'llm_tokens':1200,'video_seconds':1.5,'sound_seconds':2}).json()
        items=result['category_estimates']
        assert result['total_estimate_complete'] is True
        assert items['language_model']['estimated_micros']==12000
        assert items['video']['estimated_micros']==300000
        assert items['sound']['estimated_micros']==60000
        assert items['image']['estimated_micros']==50000
        assert items['voice']['estimated_micros']>0
        assert result['partial_planning_total_micros']==sum(item['estimated_micros'] for item in items.values())
        assert result['estimated_max_micros']==0 and result['confirmed_actual_micros'] is None
        assert 'not confirmed charges or spending limits' in result['note']
        assert client.get('/api/cost-capabilities').json()['paid_enabled'] is False
    finally:
        assert client.put(endpoint,json={}).status_code==200
