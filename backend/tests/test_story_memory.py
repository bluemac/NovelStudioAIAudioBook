def test_future_and_expired_facts_are_not_supplied_to_earlier_chapters(client):
    novel = client.post('/api/novels', json={'title':'Continuity'}).json()
    base = f"/api/novels/{novel['id']}"
    first = client.post(base+'/chapters',json={'title':'First','number':1,'text':'Mira walked under the old tower.'}).json()
    second = client.post(base+'/chapters',json={'title':'Second','number':2,'text':'Mira returned.'}).json()
    def add(category, subject, content, start, end=None):
        response = client.post(base+'/story-facts',json={'category':category,'subject':subject,'content':content,'start_chapter':start,'end_chapter':end})
        assert response.status_code == 201
        return response.json()
    add('appearance','Mira','Blue cloak',1,1)
    future = add('injury','Mira','Lost her left hand',2)
    add('location','Old tower','A stone tower',1)
    context1 = client.get(f"/api/chapters/{first['id']}/story-context").json()
    assert any(f['content']=='Blue cloak' for f in context1)
    assert not any('Lost her left hand' in f['content'] for f in context1)
    plan1 = client.post(f"/api/chapters/{first['id']}/analyze").json()
    assert 'Blue cloak' in plan1['scenes'][0]['visual_prompt']
    assert 'Lost her left hand' not in plan1['scenes'][0]['visual_prompt']
    context2 = client.get(f"/api/chapters/{second['id']}/story-context").json()
    assert any('Lost her left hand' in f['content'] for f in context2)
    assert not any(f['content']=='Blue cloak' for f in context2)
    assert client.put(f"/api/story-facts/{future['id']}",json={'category':'injury','subject':'Mira','content':'Healed','start_chapter':3,'end_chapter':2}).status_code == 422

def test_context_is_bounded_and_prioritizes_mentioned_subjects(client):
    novel = client.post('/api/novels', json={'title':'Bounded memory'}).json()
    base = f"/api/novels/{novel['id']}"
    chapter = client.post(base+'/chapters',json={'title':'First','number':1,'text':'Elara walked.'}).json()
    for index in range(15):
        client.post(base+'/story-facts',json={'category':'event','subject':f'Other{index}','content':'x'*600,'start_chapter':1})
    client.post(base+'/story-facts',json={'category':'appearance','subject':'Elara','content':'Silver eyes','start_chapter':1})
    context = client.get(f"/api/chapters/{chapter['id']}/story-context").json()
    assert len(context) == 12 and context[0]['subject'] == 'Elara'
    assert all(len(f['content']) <= 400 for f in context)


def test_overlapping_story_facts_can_be_reviewed_and_resolved(client):
    novel = client.post('/api/novels', json={'title':'Review overlaps'}).json()
    other = client.post('/api/novels', json={'title':'Other universe'}).json()
    base = f"/api/novels/{novel['id']}"
    def add(base_path, subject, content, start, end=None, category='clothing'):
        result = client.post(base_path+'/story-facts', json={'subject':subject, 'content':content,
            'category':category, 'start_chapter':start, 'end_chapter':end})
        assert result.status_code == 201
        return result.json()
    first = add(base, 'Mira', 'Blue cloak', 1, 4)
    second = add(base, 'mira', 'Red cloak', 4, 8)
    add(base, 'Mira', 'Blue cloak', 1, 4)
    add(base, 'Mira', 'Green cloak', 9)
    add(base, 'Mira', 'A scar', 1, category='injury')
    add(f"/api/novels/{other['id']}", 'Mira', 'Different world', 1)
    overlaps = client.get(base+'/story-fact-overlaps').json()
    ids = {(pair['first']['id'], pair['second']['id']) for pair in overlaps['pairs']}
    assert (first['id'], second['id']) in ids
    assert len(ids) == 2 and not overlaps['truncated']
    result = client.put(f"/api/story-facts/{second['id']}", json={'subject':'mira','content':'Red cloak',
        'category':'clothing','start_chapter':5,'end_chapter':8})
    assert result.status_code == 200
    assert client.get(base+'/story-fact-overlaps').json()['pairs'] == []
    assert client.get('/api/novels/999999/story-fact-overlaps').status_code == 404


def test_overlap_decisions_are_versioned_and_can_be_reopened(client):
    novel = client.post('/api/novels',json={'title':'Decisions'}).json()
    other = client.post('/api/novels',json={'title':'Other decisions'}).json()
    base=f"/api/novels/{novel['id']}"
    def add(text):
        return client.post(base+'/story-facts',json={'category':'clothing','subject':'Mira','content':text,'start_chapter':1}).json()
    first, second = add('Blue cloak'), add('Red cloak')
    response=client.post(base+'/story-fact-decisions',json={'first_id':second['id'],'second_id':first['id'],'decision':'retain_both'})
    assert response.status_code == 200
    decision = response.json()
    assert client.get(base+'/story-fact-overlaps').json()['pairs'] == []
    assert len(client.get(base+'/story-facts').json()) == 2
    assert client.get(base+'/story-fact-decisions').json()[0]['current']
    assert client.delete(f"/api/novels/{other['id']}/story-fact-decisions/{decision['id']}").status_code == 404
    assert client.put(f"/api/story-facts/{second['id']}",json={'category':'clothing','subject':'Mira','content':'Gold cloak','start_chapter':1}).status_code == 200
    assert len(client.get(base+'/story-fact-overlaps').json()['pairs']) == 1
    assert not client.get(base+'/story-fact-decisions').json()[0]['current']
    assert client.post(base+'/story-fact-decisions',json={'first_id':first['id'],'second_id':second['id'],'decision':'dismiss'}).status_code == 200
    assert client.get(base+'/story-fact-overlaps').json()['pairs'] == []
    assert client.delete(base+f"/story-fact-decisions/{decision['id']}").status_code == 204
    assert len(client.get(base+'/story-fact-overlaps').json()['pairs']) == 1


def test_deleting_a_fact_removes_its_review_decision(client):
    novel=client.post('/api/novels',json={'title':'Delete reviewed fact'}).json()
    base=f"/api/novels/{novel['id']}"
    facts=[client.post(base+'/story-facts',json={'category':'injury','subject':'Mira','content':value,'start_chapter':1}).json() for value in ('Scar','Burn')]
    decision=client.post(base+'/story-fact-decisions',json={'first_id':facts[0]['id'],'second_id':facts[1]['id'],'decision':'retain_both'}).json()
    assert client.delete(f"/api/story-facts/{facts[0]['id']}").status_code == 204
    assert client.get(base+'/story-fact-decisions').json() == []
    assert client.delete(base+f"/story-fact-decisions/{decision['id']}").status_code == 404
