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
