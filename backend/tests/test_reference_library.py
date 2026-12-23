def test_reference_candidates_are_independently_approved_and_novel_scoped(client):
    import io
    from PIL import Image
    novel = client.post('/api/novels',json={'title':'Reference gallery'}).json()
    other = client.post('/api/novels',json={'title':'Other gallery'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hi,” Mira said.'}).json()
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    character = client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    image = io.BytesIO(); Image.new('RGB',(64,64),'purple').save(image,format='PNG')
    def upload(novel_id,name):
        return client.post(f'/api/novels/{novel_id}/images',data={'name':name},files={'file':('a.png',image.getvalue(),'image/png')}).json()['id']
    first, second, foreign = upload(novel['id'],'Front'), upload(novel['id'],'Profile'), upload(other['id'],'Foreign')
    base=f"/api/characters/{character['id']}/references"
    assert client.post(base,json={'image_asset_id':foreign}).status_code == 400
    a=client.post(base,json={'image_asset_id':first,'label':'Front','approved':True,'start_chapter':2}).json()
    b=client.post(base,json={'image_asset_id':second,'angle':'side'}).json()
    assert a['approved'] and not b['approved']
    assert client.post(base,json={'image_asset_id':first}).status_code == 409
    assert client.put(base+f"/{b['id']}",json={'image_asset_id':second,'start_chapter':4,'end_chapter':3}).status_code == 422
    assert client.put(base+f"/{b['id']}",json={'image_asset_id':second,'angle':'side','approved':True,'start_chapter':4}).status_code == 200
    assert len(client.get(base).json()) == 2
    assert client.delete(base+f"/{a['id']}").status_code == 204
    assert client.get(f'/api/images/{first}/file').status_code == 200
    assert client.get(base).json()[0]['id'] == b['id']


def test_reference_revision_prevents_concurrent_overwrite_and_stale_removal(client):
    from concurrent.futures import ThreadPoolExecutor
    import io
    from PIL import Image
    novel=client.post('/api/novels',json={'title':'Reference conflicts'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hi,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    image=io.BytesIO();Image.new('RGB',(16,16),'blue').save(image,format='PNG')
    image_id=client.post(f"/api/novels/{novel['id']}/images",data={'name':'Portrait'},files={'file':('portrait.png',image.getvalue(),'image/png')}).json()['id']
    base=f"/api/characters/{character['id']}/references"
    reference=client.post(base,json={'image_asset_id':image_id}).json()
    assert reference['revision']==0
    url=f"{base}/{reference['id']}"
    def change(label):
        return client.put(url,json={'image_asset_id':image_id,'label':label,'expected_revision':0})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(change,['First editor','Second editor']))
    assert sorted(result.status_code for result in results)==[200,409]
    latest=client.get(base).json()[0]
    assert latest['revision']==1 and latest['label'] in ('First editor','Second editor')
    assert client.delete(url+'?expected_revision=0').status_code==409
    assert client.put(f"/api/characters/{character['id']}/reference",json={'image_asset_id':image_id}).status_code==200
    assert client.get(base).json()[0]['revision']==2
    assert client.delete(url+'?expected_revision=1').status_code==409
    legacy=client.put(url,json={'image_asset_id':image_id,'label':'Legacy edit'})
    assert legacy.status_code==200 and legacy.json()['revision']==3
    assert client.delete(url+'?expected_revision=2').status_code==409
    assert client.delete(url+'?expected_revision=3').status_code==204
