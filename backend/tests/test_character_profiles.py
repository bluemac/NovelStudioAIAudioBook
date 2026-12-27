def test_profiles_and_aliases_are_scoped_and_do_not_leak_into_context(client):
    novel = client.post('/api/novels', json={'title':'Character profiles'}).json()
    other = client.post('/api/novels', json={'title':'Other characters'}).json()
    def chapter(novel_id, number, text):
        item = client.post(f'/api/novels/{novel_id}/chapters',json={'title':f'Chapter {number}','number':number,'text':text}).json()
        assert client.post(f"/api/chapters/{item['id']}/analyze").status_code == 200
        return item
    first = chapter(novel['id'], 1, '“Hello,” Mira said.')
    character = client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    character_id = character['id']
    profile_url = f'/api/characters/{character_id}/profile'
    assert client.put(profile_url,json={'appearance':'Silver scar','relationships':'Later revealed sibling'}).status_code == 200
    assert client.get(profile_url).json()['profile']['appearance'] == 'Silver scar'
    assert not any('Silver scar' in fact['content'] for fact in client.get(f"/api/chapters/{first['id']}/story-context").json())
    assert not any('Later revealed sibling' in fact['content'] for fact in client.get(f"/api/chapters/{first['id']}/story-context").json())
    assert client.put(profile_url,json={'appearance':'x'*2001}).status_code == 422
    aliases_url = f'/api/characters/{character_id}/aliases'
    alias = client.post(aliases_url,json={'name':'The   Wanderer','known_from':1}).json()
    assert client.post(aliases_url,json={'name':'the wanderer'}).status_code == 409
    assert client.post(aliases_url,json={'name':'MIRA'}).status_code == 409
    assert client.post(aliases_url,json={'name':'Narrator'}).status_code == 409
    second = chapter(novel['id'], 2, '“Wait,” Wanderer said.')
    # Exact aliases resolve; an unrelated name does not merge automatically.
    assert len(client.get(f"/api/novels/{novel['id']}/characters").json()) == 2
    plan = client.get(f"/api/novels/{novel['id']}/chapters").json()[1]['plan']
    import json
    plan = json.loads(plan)
    plan['scenes'][0]['segments'][0]['speaker'] = 'The Wanderer'
    assert client.put(f"/api/chapters/{second['id']}/plan",json=plan).json()['scenes'][0]['segments'][0]['speaker'] == 'Mira'
    other_chapter = chapter(other['id'], 1, '“Hello,” Mira said.')
    other_character = client.get(f"/api/novels/{other['id']}/characters").json()[0]
    assert client.post(f"/api/characters/{other_character['id']}/aliases",json={'name':'The Wanderer'}).status_code == 201
    assert client.delete(f"/api/characters/{other_character['id']}/aliases/{alias['id']}").status_code == 404
    assert client.delete(f"{aliases_url}/{alias['id']}").status_code == 204
    assert client.get(profile_url).json()['aliases'] == []


def test_profile_revision_rejects_concurrent_edits_and_supports_legacy_clients(client):
    from concurrent.futures import ThreadPoolExecutor
    novel=client.post('/api/novels',json={'title':'Profile conflicts'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    url=f"/api/characters/{character['id']}/profile"
    assert client.get(url).json()['revision'] == 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda value:client.put(url,json={'appearance':value,'expected_revision':0}), ['A','B']))
    assert sorted(response.status_code for response in responses)==[200,409]
    current=client.get(url).json()
    assert current['revision']==1 and current['profile']['appearance'] in ('A','B')
    assert client.put(url,json={'appearance':'stale','expected_revision':0}).status_code == 409
    assert client.get(url).json()['profile']['appearance']==current['profile']['appearance']
    # Legacy clients remain supported, but do not receive conflict protection.
    assert client.put(url,json={'appearance':'legacy'}).json()['revision']==2
    assert client.put(url,json={'appearance':'latest','expected_revision':2}).json()['revision']==3


def test_alias_revision_protects_chapter_updates_and_removal(client):
    from concurrent.futures import ThreadPoolExecutor
    novel=client.post('/api/novels',json={'title':'Alias conflicts'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    character=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    base=f"/api/characters/{character['id']}/aliases"
    alias=client.post(base,json={'name':'Wanderer','known_from':1}).json()
    assert alias['revision']==0
    url=f"{base}/{alias['id']}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda value:client.patch(url,json={'name':'Wanderer','known_from':value,'expected_revision':0}), [2,3]))
    assert sorted(response.status_code for response in responses)==[200,409]
    assert client.delete(url,params={'expected_revision':0}).status_code==409
    current=client.get(f"/api/characters/{character['id']}/profile").json()['aliases'][0]
    assert current['revision']==1 and current['known_from'] in (2,3)
    assert client.delete(url,params={'expected_revision':1}).status_code==204


def test_character_suggestions_are_scoped_and_do_not_merge(client):
    novel = client.post('/api/novels', json={'title':'Suggestions'}).json()
    other = client.post('/api/novels', json={'title':'Other suggestions'}).json()
    def discover(novel_id, number, name):
        chapter = client.post(f'/api/novels/{novel_id}/chapters',json={'title':'One','number':number,'text':f'“Hello,” {name} said.'}).json()
        assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    discover(novel['id'],1,'Mira'); discover(novel['id'],2,'Mina'); discover(other['id'],1,'Mira')
    characters = client.get(f"/api/novels/{novel['id']}/characters").json()
    mira = next(c for c in characters if c['name']=='Mira')
    assert client.post(f"/api/characters/{mira['id']}/aliases",json={'name':'Wanderer','known_from':1}).status_code == 201
    endpoint = f"/api/novels/{novel['id']}/character-suggestions"
    suggestions = client.get(endpoint,params={'name':'wanderer'}).json()
    assert len(suggestions)==1 and suggestions[0]['name']=='Mira' and suggestions[0]['score']==1
    ambiguous = client.get(endpoint,params={'name':'Mia'}).json()
    assert {c['name'] for c in ambiguous} == {'Mira','Mina'}
    assert len(client.get(f"/api/novels/{novel['id']}/characters").json()) == 2
    assert client.get('/api/novels/999999/character-suggestions',params={'name':'Mira'}).status_code == 404


def test_relationship_notes_persist_and_legacy_profile_saves_do_not_erase_them(client):
    novel = client.post('/api/novels', json={'title':'Relationship notes'}).json()
    chapter = client.post(f"/api/novels/{novel['id']}/chapters", json={'title':'One','number':1,'text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code == 200
    character = client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    url = f"/api/characters/{character['id']}/profile"
    saved = client.put(url, json={'relationships':'Sister of Rowan','appearance':'Silver hair','expected_revision':0})
    assert saved.status_code == 200 and saved.json()['relationships'] == 'Sister of Rowan'
    legacy = client.put(url, json={'appearance':'Dark hair','expected_revision':saved.json()['revision']})
    assert legacy.status_code == 200 and legacy.json()['relationships'] == 'Sister of Rowan'
    reloaded = client.get(url).json()['profile']
    assert reloaded['appearance'] == 'Dark hair' and reloaded['relationships'] == 'Sister of Rowan'
    cleared = client.put(url, json={'relationships':'','expected_revision':legacy.json()['revision']})
    assert cleared.status_code == 200 and cleared.json()['relationships'] == ''


def test_manual_character_creation_assigns_voices_and_reuses_names_in_plans(client):
    novel=client.post('/api/novels',json={'title':'Manual cast'}).json()
    base=f"/api/novels/{novel['id']}"
    first=client.post(base+'/characters',json={'name':'  Mira  '})
    second=client.post(base+'/characters',json={'name':'Rowan'})
    assert first.status_code==second.status_code==201
    assert first.json()['name']=='Mira' and first.json()['voice_id']!=second.json()['voice_id']
    assert client.post(base+'/characters',json={'name':'mira'}).status_code==409
    assert client.post(base+'/characters',json={'name':'Narrator'}).status_code==409
    assert client.post(base+'/characters',json={'name':' '}).status_code==422
    assert client.post(f"/api/characters/{first.json()['id']}/aliases",json={'name':'Wanderer','known_from':1}).status_code==201
    assert client.post(base+'/characters',json={'name':'Wanderer'}).status_code==409
    chapter=client.post(base+'/chapters',json={'number':1,'title':'One','text':'“Hello,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    characters=client.get(base+'/characters').json()
    assert len(characters)==2 and next(c for c in characters if c['name']=='Mira')['id']==first.json()['id']
