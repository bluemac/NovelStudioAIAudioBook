def create_chapter(client, novel, number, text):
    return client.post(f"/api/novels/{novel}/chapters", json={'number':number, 'title':f'Chapter {number}', 'text':text}).json()


def test_reviewed_entity_links_are_scoped_and_chapter_valid(client):
    novel = client.post('/api/novels',json={'title':'Entity universe'}).json()['id']
    other = client.post('/api/novels',json={'title':'Other universe'}).json()['id']
    base=f'/api/novels/{novel}'
    early = client.post(base+'/story-facts',json={'category':'location','subject':'Tower','content':'Old tower','start_chapter':1}).json()
    late = client.post(base+'/story-facts',json={'category':'location','subject':'Tower','content':'Broken tower','start_chapter':3}).json()
    entity = client.post(base+'/story-entities',json={'category':'location','name':'Tower','known_from':2})
    assert entity.status_code==201
    entity_id=entity.json()['id']
    assert client.post(base+'/story-entities',json={'category':'location','name':' TOWER ','known_from':1}).status_code==201
    assert client.post(base+'/story-entities',json={'category':'character','name':'Tower','known_from':1}).status_code==201
    results=client.get(base+'/story-entities',params={'chapter':3,'q':'TOWER'}).json()
    assert len(results)==3 and {item['category'] for item in results}=={'character','location'}
    foreign=client.post(f'/api/novels/{other}/story-entities',json={'category':'location','name':'Tower','known_from':1}).json()
    assert client.post(f"/api/story-facts/{early['id']}/entities",json={'entity_id':entity_id}).status_code==400
    assert client.post(f"/api/story-facts/{late['id']}/entities",json={'entity_id':foreign['id']}).status_code==404
    url=f"/api/story-facts/{late['id']}/entities"
    assert client.post(url,json={'entity_id':entity_id}).status_code==201
    assert client.post(url,json={'entity_id':entity_id}).status_code==409
    assert client.get(url).json()[0]['id']==entity_id
    assert all(row['id']!=entity_id for row in client.get(base+'/story-entities?chapter=1').json())
    update={'category':'location','subject':'Tower','content':'Broken tower','start_chapter':1}
    assert client.put(f"/api/story-facts/{late['id']}",json=update).status_code==400
    assert client.delete(url+f'/{entity_id}').status_code==204
    assert client.put(f"/api/story-facts/{late['id']}",json=update).status_code==200
    assert client.post(url,json={'entity_id':entity_id}).status_code==400


def test_fact_date_cannot_race_entity_link_into_an_earlier_chapter(client,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    import time
    from backend.api import main
    from backend.models import StoryEntity
    novel=client.post('/api/novels',json={'title':'Entity chronology race'}).json()['id']
    base=f'/api/novels/{novel}'
    fact=client.post(base+'/story-facts',json={'category':'location','subject':'Tower','content':'Built','start_chapter':3}).json()
    entity=client.post(base+'/story-entities',json={'category':'location','name':'Tower','known_from':2}).json()
    original=main.require;entered=threading.Event();release=threading.Event();change_started=threading.Event()
    def pause_after_entity(db,cls,item_id):
        result=original(db,cls,item_id)
        if cls is StoryEntity and item_id==entity['id']:
            entered.set()
            assert release.wait(5)
        return result
    monkeypatch.setattr(main,'require',pause_after_entity)
    def change_fact():
        change_started.set()
        return client.put(f"/api/story-facts/{fact['id']}",json={'category':'location','subject':'Tower','content':'Built','start_chapter':1})
    with ThreadPoolExecutor(max_workers=2) as pool:
        linking=pool.submit(client.post,f"/api/story-facts/{fact['id']}/entities",json={'entity_id':entity['id']})
        assert entered.wait(5)
        changing=pool.submit(change_fact)
        try:
            assert change_started.wait(5)
            time.sleep(.1)
            assert not changing.done()
        finally: release.set()
        assert linking.result(timeout=5).status_code==201
        assert changing.result(timeout=5).status_code==400
    assert client.get(f"/api/story-facts/{fact['id']}/entities").json()[0]['known_from']==2


def test_stale_unlink_cannot_remove_a_recreated_link(client):
    novel=client.post('/api/novels',json={'title':'Link identity'}).json()['id']
    base=f'/api/novels/{novel}'
    fact=client.post(base+'/story-facts',json={'category':'location','subject':'Tower','content':'Built','start_chapter':1}).json()
    entity=client.post(base+'/story-entities',json={'category':'location','name':'Tower','known_from':1}).json()
    url=f"/api/story-facts/{fact['id']}/entities";target=f"{url}/{entity['id']}"
    first=client.post(url,json={'entity_id':entity['id']}).json()
    assert client.get(url).json()[0]['link_id']==first['link_id']
    assert client.delete(target,params={'expected_link_id':first['link_id']}).status_code==204
    second=client.post(url,json={'entity_id':entity['id']}).json()
    assert second['link_id']!=first['link_id']
    assert client.delete(target,params={'expected_link_id':first['link_id']}).status_code==409
    assert client.get(url).json()[0]['link_id']==second['link_id']
    # Compatibility: old clients may unlink without a link ID but lack this protection.
    assert client.delete(target).status_code==204


def test_evidence_is_preserved_and_fact_cannot_move_before_source(client):
    novel=client.post('/api/novels',json={'title':'Source timeline'}).json()['id']
    chapter=create_chapter(client,novel,3,'The tower fell.')
    proposal=client.post(f"/api/chapters/{chapter['id']}/continuity-proposals").json()[0]
    fact_data={'category':'location','subject':'Tower','content':'It fell','start_chapter':3}
    fact=client.post(f"/api/continuity-proposals/{proposal['id']}/accept",json=fact_data).json()
    evidence=client.get(f"/api/story-facts/{fact['id']}/evidence").json()
    assert evidence[0]['source']['excerpt']=='The tower fell.'
    fact_data['start_chapter']=1
    assert client.put(f"/api/story-facts/{fact['id']}",json=fact_data).status_code==400
    assert client.get(f"/api/novels/{novel}/story-facts").json()[0]['start_chapter']==3
    assert client.delete(f"/api/story-facts/{fact['id']}").status_code==204


def test_character_links_are_explicit_and_novel_scoped(client):
    novel=client.post('/api/novels',json={'title':'Entity characters'}).json()['id']
    other=client.post('/api/novels',json={'title':'Other character entity'}).json()['id']
    chapter=create_chapter(client,novel,1,'“Go,” Mira said.')
    client.post(f"/api/chapters/{chapter['id']}/analyze")
    character=client.get(f'/api/novels/{novel}/characters').json()[0]
    payload={'category':'character','name':'Wrong label','known_from':1,'character_id':character['id']}
    assert client.post(f'/api/novels/{other}/story-entities',json=payload).status_code==404
    result=client.post(f'/api/novels/{novel}/story-entities',json=payload)
    assert result.status_code==201
    assert result.json()['character_id']==character['id'] and result.json()['name']=='Mira'
    assert client.post(f'/api/novels/{novel}/story-entities',json=payload).status_code==409
    payload['category']='location'
    assert client.post(f'/api/novels/{novel}/story-entities',json=payload).status_code==422


def test_deleting_fact_removes_entity_links(client):
    from sqlalchemy import select
    from backend.database.db import Session
    from backend.models import StoryFactEntity
    novel=client.post('/api/novels',json={'title':'Entity link deletion'}).json()['id']
    base=f'/api/novels/{novel}'
    fact=client.post(base+'/story-facts',json={'category':'object','subject':'Lantern','content':'Silver','start_chapter':1}).json()
    entity=client.post(base+'/story-entities',json={'category':'object','name':'Lantern','known_from':1}).json()
    assert client.post(f"/api/story-facts/{fact['id']}/entities",json={'entity_id':entity['id']}).status_code==201
    assert client.delete(f"/api/story-facts/{fact['id']}").status_code==204
    with Session() as db:
        assert db.scalar(select(StoryFactEntity).where(StoryFactEntity.fact_id==fact['id'])) is None


def test_linked_names_surface_conflicts_without_auto_resolution(client):
    novel=client.post('/api/novels',json={'title':'Reviewed alias conflict'}).json()['id']
    base=f'/api/novels/{novel}'
    def fact(subject, content):
        return client.post(base+'/story-facts',json={'category':'injury','subject':subject,'content':content,'start_chapter':1}).json()
    first, second=fact('Mira','Left arm injured'), fact('The Wanderer','No injuries')
    entity=client.post(base+'/story-entities',json={'category':'character','name':'Mira','known_from':1}).json()
    assert client.get(base+'/story-fact-overlaps').json()['pairs']==[]
    for item in (first,second):
        assert client.post(f"/api/story-facts/{item['id']}/entities",json={'entity_id':entity['id']}).status_code==201
    pairs=client.get(base+'/story-fact-overlaps').json()['pairs']
    assert len(pairs)==1 and (pairs[0]['first']['id'],pairs[0]['second']['id'])==(first['id'],second['id'])
    assert client.post(base+'/story-fact-decisions',json={'first_id':first['id'],'second_id':second['id'],'decision':'retain_both'}).status_code==200
    assert client.get(base+'/story-fact-overlaps').json()['pairs']==[]
    assert len(client.get(base+'/story-facts').json())==2
    assert client.delete(f"/api/story-facts/{second['id']}/entities/{entity['id']}").status_code==204
    assert client.post(f"/api/story-facts/{second['id']}/entities",json={'entity_id':entity['id']}).status_code==201
    assert len(client.get(base+'/story-fact-overlaps').json()['pairs']) == 0
    another=client.post(base+'/story-entities',json={'category':'object','name':'Ring','known_from':1}).json()
    assert client.post(f"/api/story-facts/{first['id']}/entities",json={'entity_id':another['id']}).status_code==201
    assert len(client.get(base+'/story-fact-overlaps').json()['pairs']) == 1
    assert not client.get(base+'/story-fact-decisions').json()[0]['current']
