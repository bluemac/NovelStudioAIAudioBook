from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


def create_character(client):
    novel=client.post('/api/novels',json={'title':'Character revisions'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    return client.get(f"/api/novels/{novel['id']}/characters").json()[0]


def test_character_revisions_protect_voice_and_description(client):
    character=create_character(client);url=f"/api/characters/{character['id']}"
    payload={'voice_id':character['voice_id'],'description':'First edit','expected_revision':character['revision']}
    first=client.put(url,json=payload)
    assert first.status_code==200 and first.json()['revision']==character['revision']+1
    stale=client.put(url,json={**payload,'description':'Stale edit'})
    assert stale.status_code==409
    assert client.get(url).json()['description']=='First edit'
    legacy=client.put(url,json={'voice_id':character['voice_id'],'description':'Legacy edit'})
    assert legacy.status_code==200 and legacy.json()['revision']==first.json()['revision']+1


def test_concurrent_character_edits_only_one_wins(client):
    character=create_character(client);url=f"/api/characters/{character['id']}"
    barrier=Barrier(2)
    def save(text):
        barrier.wait(timeout=5)
        return client.put(url,json={'voice_id':character['voice_id'],'description':text,'expected_revision':character['revision']}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool: statuses=list(pool.map(save,['First','Second']))
    assert sorted(statuses)==[200,409]


def test_concurrent_chapter_analysis_creates_one_shared_character(client,monkeypatch):
    from backend.api import main
    novel=client.post('/api/novels',json={'title':'Concurrent identity resolution'}).json()
    chapters=[client.post(f"/api/novels/{novel['id']}/chapters",json={'title':str(number),'number':number,'text':'“Hello,” Mira said.'}).json() for number in (1,2)]
    barrier=Barrier(2);original=main.persist_plan_revision
    def synchronize(db,chapter,plan,revision):
        barrier.wait(timeout=10)
        return original(db,chapter,plan,revision)
    monkeypatch.setattr(main,'persist_plan_revision',synchronize)
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses=list(pool.map(lambda chapter:client.post(f"/api/chapters/{chapter['id']}/analyze").status_code,chapters))
    assert statuses==[200,200]
    characters=client.get(f"/api/novels/{novel['id']}/characters").json()
    assert [character['name'] for character in characters]==['Mira']


def test_alias_creation_and_chapter_analysis_cannot_claim_same_name(client):
    novel=client.post('/api/novels',json={'title':'Alias resolution race'}).json()
    first=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Go,” Kora said.'}).json()
    second=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'Two','number':2,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{first['id']}/analyze").status_code==200
    person=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    barrier=Barrier(2)
    def analyze():
        barrier.wait(timeout=5)
        return client.post(f"/api/chapters/{second['id']}/analyze").status_code
    def alias():
        barrier.wait(timeout=5)
        return client.post(f"/api/characters/{person['id']}/aliases",json={'name':'Mira','known_from':1}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        first_result=pool.submit(analyze);second_result=pool.submit(alias)
        analysis_status=first_result.result(timeout=10);alias_status=second_result.result(timeout=10)
    assert analysis_status==200 and alias_status in (201,409)
    names={character['name'] for character in client.get(f"/api/novels/{novel['id']}/characters").json()}
    assert names==({'Kora'} if alias_status==201 else {'Kora','Mira'})


def test_narrator_variants_do_not_create_character_records(client):
    novel=client.post('/api/novels',json={'title':'Narrator variants'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'A gate opened.'}).json()
    url=f"/api/chapters/{chapter['id']}"
    plan=client.post(url+'/analyze').json()
    plan['scenes'][0]['segments'][0]['speaker']='ｎａｒｒａｔｏｒ'
    plan['scenes'][0]['characters']=['NARRATOR']
    response=client.put(url+'/plan',json=plan)
    assert response.status_code==200
    saved=client.get(url+'/plan-revisions').json()['plan']
    assert saved['scenes'][0]['segments'][0]['speaker']=='Narrator'
    assert saved['scenes'][0]['characters']==[]
    assert client.get(f"/api/novels/{novel['id']}/characters").json()==[]


def test_deleted_alias_id_is_not_reused_by_replacement(client):
    person=create_character(client);base=f"/api/characters/{person['id']}/aliases"
    alias=client.post(base,json={'name':'Wanderer','known_from':1}).json()
    assert client.delete(f"{base}/{alias['id']}",params={'expected_revision':alias['revision']}).status_code==204
    replacement=client.post(base,json={'name':'Wanderer','known_from':1}).json()
    assert replacement['id']!=alias['id']
    assert client.delete(f"{base}/{alias['id']}",params={'expected_revision':alias['revision']}).status_code==404
    assert client.get(f"/api/characters/{person['id']}/profile").json()['aliases'][0]['id']==replacement['id']


def test_deleted_reference_id_is_not_reused_by_replacement(client):
    import io
    from PIL import Image
    person=create_character(client);novel_id=person['novel_id']
    image=io.BytesIO();Image.new('RGB',(16,16),'purple').save(image,format='PNG')
    asset=client.post(f'/api/novels/{novel_id}/images',data={'name':'Portrait'},files={'file':('portrait.png',image.getvalue(),'image/png')}).json()
    base=f"/api/characters/{person['id']}/references"
    item=client.post(base,json={'image_asset_id':asset['id']}).json()
    assert client.delete(f"{base}/{item['id']}",params={'expected_revision':item['revision']}).status_code==204
    replacement=client.post(base,json={'image_asset_id':asset['id']}).json()
    assert replacement['id']!=item['id']
    assert client.delete(f"{base}/{item['id']}",params={'expected_revision':item['revision']}).status_code==404
    assert client.get(base).json()[0]['id']==replacement['id']
