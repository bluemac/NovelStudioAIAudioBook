from backend.models import Character, CharacterAlias
from backend.database.db import Session
from backend.services.characters import normalize_name


def test_chapter_scoped_suggestions_and_atomic_review(client):
    novel=client.post('/api/novels',json={'title':'Scoping'}).json()
    other=client.post('/api/novels',json={'title':'Other'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':2,'title':'Two','text':'A lantern shines.'}).json()
    proposal=client.post(f"/api/chapters/{chapter['id']}/continuity-proposals").json()[0]
    with Session() as db:
        character=Character(novel_id=novel['id'],name='Mira',voice_id='en-us',description='')
        db.add(character);db.flush()
        db.add_all([CharacterAlias(novel_id=novel['id'],character_id=character.id,name='Wanderer',normalized=normalize_name('Wanderer'),known_from=3), CharacterAlias(novel_id=novel['id'],character_id=character.id,name='Guide',normalized=normalize_name('Guide'),known_from=2),CharacterAlias(novel_id=novel['id'],character_id=character.id,name='Unknown',normalized=normalize_name('Unknown'))]);db.commit();char_id=character.id
    entity=client.post(f"/api/novels/{novel['id']}/story-entities",json={'name':'Mira','category':'character','character_id':char_id,'known_from':1}).json()
    for name,known in [('Mira',2),('Mira',4)]:
        assert client.post(f"/api/novels/{novel['id']}/story-entities",json={'name':name,'category':'location','known_from':known}).status_code==201
    foreign=client.post(f"/api/novels/{other['id']}/story-entities",json={'name':'Guide','category':'location','known_from':1}).json()
    url=f"/api/continuity-proposals/{proposal['id']}/entity-suggestions"
    assert client.get(url,params={'subject':'Wanderer','chapter':2}).json()==[]
    assert client.get(url,params={'subject':'Unknown','chapter':2}).json()==[]
    result=client.get(url,params={'subject':'ＧＵＩＤＥ','chapter':2}).json()
    assert [x['id'] for x in result]==[entity['id']] and result[0]['match_type']=='alias'
    same=client.get(url,params={'subject':'MIRA','chapter':2}).json()
    assert len(same)==2 and all(item['ambiguous'] for item in same)
    assert all(item['known_from']<=2 for item in same)
    data={'category':'character','subject':'Guide','content':'A lantern shines','start_chapter':2,'entity_id':foreign['id']}
    assert client.post(f"/api/continuity-proposals/{proposal['id']}/accept",json=data).status_code==404
    data['entity_id']=entity['id']; accepted=client.post(f"/api/continuity-proposals/{proposal['id']}/accept",json=data)
    assert accepted.status_code==200,accepted.text
    assert client.get(f"/api/story-facts/{accepted.json()['id']}/entities").json()[0]['id']==entity['id']
    assert client.post(f"/api/chapters/{chapter['id']}/continuity-proposals").json()[0]['status']=='accepted'


def test_alias_date_controls_plan_resolution_and_can_be_revised(client):
    novel=client.post('/api/novels',json={'title':'Alias chronology'}).json()
    chapter=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':2,'title':'Two','text':'“Wait,” Mira said.'}).json()
    plan=client.post(f"/api/chapters/{chapter['id']}/analyze").json()
    char=client.get(f"/api/novels/{novel['id']}/characters").json()[0]
    url=f"/api/characters/{char['id']}/aliases"
    alias=client.post(url,json={'name':'The Wanderer','known_from':3}).json()
    plan['scenes'][0]['segments'][0]['speaker']='The Wanderer'
    save=f"/api/chapters/{chapter['id']}/plan"
    rejected=client.put(save,json=plan);assert rejected.status_code==409 and 'applicable chapter' in rejected.text
    assert client.patch(f"{url}/{alias['id']}",json={'name':'The Wanderer','known_from':2}).status_code==200
    accepted=client.put(save,json=plan);assert accepted.status_code==200
    assert accepted.json()['scenes'][0]['segments'][0]['speaker']==char['name']


def test_context_prioritizes_reviewed_alias_only_after_alias_is_known(client):
    novel=client.post('/api/novels',json={'title':'Context alias chronology'}).json()
    base=f"/api/novels/{novel['id']}"
    chapter=client.post(base+'/chapters',json={'number':1,'title':'One','text':'“Go,” Mira said.'}).json()
    assert client.post(f"/api/chapters/{chapter['id']}/analyze").status_code==200
    character=client.get(base+'/characters').json()[0]
    assert client.post(f"/api/characters/{character['id']}/aliases",json={'name':'The Wanderer','known_from':4}).status_code==201
    entity=client.post(base+'/story-entities',json={'name':'Mira','category':'character','known_from':1,'character_id':character['id']}).json()
    fact=client.post(base+'/story-facts',json={'category':'injury','subject':'Mira','content':'Old injury','start_chapter':1}).json()
    assert client.post(f"/api/story-facts/{fact['id']}/entities",json={'entity_id':entity['id']}).status_code==201
    for index in range(13):
        assert client.post(base+'/story-facts',json={'category':'event','subject':f'Elsewhere {index}','content':f'Unrelated {index}','start_chapter':2}).status_code==201
    def context(number):
        item=client.post(base+'/chapters',json={'number':number,'title':f'Chapter {number}','text':'The Wanderer walked.'}).json()
        return client.get(f"/api/chapters/{item['id']}/story-context").json()
    early=context(2);later=context(4)
    assert len(early)==12 and not any(item['content']=='Old injury' for item in early)
    assert len(later)==12 and later[0]['content']=='Old injury'


def test_chapter_aliases_require_known_character_and_alias_dates(client):
    from backend.models import StoryEntity
    novel=client.post('/api/novels',json={'title':'Chapter alias visibility'}).json()
    other=client.post('/api/novels',json={'title':'Other alias visibility'}).json()
    early=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':1,'title':'Early','text':'The guide waits.'}).json()
    later=client.post(f"/api/novels/{novel['id']}/chapters",json={'number':3,'title':'Later','text':'The guide returns.'}).json()
    with Session() as db:
        character=Character(novel_id=novel['id'],name='Mira',voice_id='en-us',description='');db.add(character);db.flush()
        db.add(StoryEntity(novel_id=novel['id'],category='character',name='Mira',normalized_name=normalize_name('Mira'),known_from=2,character_id=character.id))
        db.add_all([CharacterAlias(novel_id=novel['id'],character_id=character.id,name='Guide',normalized=normalize_name('Guide'),known_from=1),
                    CharacterAlias(novel_id=novel['id'],character_id=character.id,name='Future',normalized=normalize_name('Future'),known_from=4),
                    CharacterAlias(novel_id=novel['id'],character_id=character.id,name='Undated',normalized=normalize_name('Undated'))])
        outsider=Character(novel_id=other['id'],name='Other',voice_id='en-us',description='');db.add(outsider);db.flush()
        db.add(StoryEntity(novel_id=other['id'],category='character',name='Other',normalized_name=normalize_name('Other'),known_from=1,character_id=outsider.id))
        db.add(CharacterAlias(novel_id=other['id'],character_id=outsider.id,name='Stranger',normalized=normalize_name('Stranger'),known_from=1));db.commit()
    assert client.get(f"/api/chapters/{early['id']}/available-character-aliases").json()==[]
    assert client.get(f"/api/chapters/{later['id']}/available-character-aliases").json()==[{'name':'Mira','entity_known_from':2,'alias':'Guide','known_from':1}]
