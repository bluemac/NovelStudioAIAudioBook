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


def test_continuity_does_not_apply_character_name_inside_another_word():
    from backend.providers.director import OfflineDirector
    context = [{'category':'appearance','subject':'Mira','content':'silver hair'}]
    plan = OfflineDirector().analyze(1, 'A mirage appeared.\n\nMira returned.', 'fantasy', context)
    assert 'silver hair' not in plan.scenes[0].visual_prompt
    assert 'silver hair' in plan.scenes[1].visual_prompt


def test_ranking_uses_complete_names_and_unicode_casefold(client):
    novel = client.post('/api/novels', json={'title':'Names and ranking'}).json()
    base = f"/api/novels/{novel['id']}"
    chapter = client.post(base+'/chapters',json={'title':'First','number':1,'text':'A mirage appeared; ÉLARA waited.'}).json()
    def add(subject, content, start=1):
        response = client.post(base+'/story-facts',json={'category':'appearance','subject':subject,'content':content,'start_chapter':start})
        assert response.status_code == 201
    add('Élara','silver cloak')
    for index in range(12): add('Mira',f'wrong character {index}')
    add('Élara','future spoiler',2)
    context = client.get(f"/api/chapters/{chapter['id']}/story-context").json()
    assert len(context) == 12
    assert context[0]['subject'] == 'Élara' and context[0]['content'] == 'silver cloak'
    assert all(item['content'] != 'future spoiler' for item in context)


def test_continuity_matches_canonically_equivalent_names_without_future_facts(client):
    from backend.providers.director import OfflineDirector
    novel=client.post('/api/novels',json={'title':'Normalized continuity'}).json()
    base=f"/api/novels/{novel['id']}"
    chapter=client.post(base+'/chapters',json={'title':'One','number':1,'text':'E\u0301lara waited.'}).json()
    for content,start in [('silver cloak',1),('future spoiler',2)]:
        assert client.post(base+'/story-facts',json={'category':'appearance','subject':'Élara','content':content,'start_chapter':start}).status_code==201
    for index in range(12):
        assert client.post(base+'/story-facts',json={'category':'event','subject':'Other','content':f'other {index}','start_chapter':1}).status_code==201
    context=client.get(f"/api/chapters/{chapter['id']}/story-context").json()
    assert context[0]['content']=='silver cloak' and all(fact['content']!='future spoiler' for fact in context)
    plan=OfflineDirector().analyze(chapter['id'],'E\u0301lara waited.','fantasy',context)
    assert 'silver cloak' in plan.scenes[0].visual_prompt and 'future spoiler' not in plan.scenes[0].visual_prompt


def test_continuity_matches_normalized_whitespace_without_word_fragments():
    from backend.agents.continuity.memory import mentions_subject
    assert mentions_subject('The Lady\n  Élara waited.', 'Lady Élara')
    assert not mentions_subject('The Grandlady Élara waited.', 'Lady Élara')


def test_overlap_review_uses_normalized_unicode_subjects_and_content(client):
    novel=client.post('/api/novels',json={'title':'Unicode overlaps'}).json()
    base=f"/api/novels/{novel['id']}"
    first=client.post(base+'/story-facts',json={'category':'appearance','subject':'ÉLARA','content':'Silver cloak','start_chapter':1}).json()
    same=client.post(base+'/story-facts',json={'category':'appearance','subject':'E\u0301lara','content':'SILVER   CLOAK','start_chapter':1}).json()
    assert client.get(base+'/story-fact-overlaps').json()['pairs']==[]
    changed=client.put(f"/api/story-facts/{same['id']}",json={'category':'appearance','subject':'E\u0301lara','content':'Blue cloak','start_chapter':1,'expected_revision':same['revision']})
    assert changed.status_code==200
    pairs=client.get(base+'/story-fact-overlaps').json()['pairs']
    assert len(pairs)==1 and {pairs[0]['first']['id'],pairs[0]['second']['id']}=={first['id'],same['id']}
    reviewed=client.post(base+'/story-fact-decisions',json={'first_id':first['id'],'second_id':same['id'],'decision':'retain_both'})
    assert reviewed.status_code==200 and client.get(base+'/story-fact-overlaps').json()['pairs']==[]
def test_story_fact_revisions_protect_concurrent_updates_and_deletion(client):
    from concurrent.futures import ThreadPoolExecutor
    novel=client.post('/api/novels',json={'title':'Fact conflicts'}).json()
    payload={'category':'event','subject':'Mira','content':'Original','start_chapter':1}
    created=client.post(f"/api/novels/{novel['id']}/story-facts",json=payload)
    assert created.status_code==201
    fact=created.json();assert fact['revision']==0
    url=f"/api/story-facts/{fact['id']}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda value:client.put(url,json={**payload,'content':value,'expected_revision':0}), ['A','B']))
    assert sorted(response.status_code for response in responses)==[200,409]
    assert client.delete(url,params={'expected_revision':0}).status_code==409
    current=client.get(f"/api/novels/{novel['id']}/story-facts").json()[0]
    assert current['revision']==1 and current['content'] in ('A','B')
    # Clients omitting the revision remain compatible but can overwrite edits.
    assert client.put(url,json={**payload,'content':'legacy'}).json()['revision']==2
    assert client.delete(url,params={'expected_revision':2}).status_code==204


def test_overlap_review_rejects_a_changed_snapshot(client):
    novel = client.post('/api/novels', json={'title': 'Review snapshots'}).json()
    base = f"/api/novels/{novel['id']}"
    payload = {'category': 'appearance', 'subject': 'Mira', 'content': 'Blue cloak', 'start_chapter': 1}
    first = client.post(base + '/story-facts', json=payload).json()
    second = client.post(base + '/story-facts', json={**payload, 'content': 'Red cloak'}).json()
    pair = client.get(base + '/story-fact-overlaps').json()['pairs'][0]
    assert client.put(f"/api/story-facts/{first['id']}", json={**payload, 'content': 'Green cloak', 'expected_revision': first['revision']}).status_code == 200
    request = {'first_id': first['id'], 'second_id': second['id'], 'decision': 'retain_both', 'expected_signature': pair['signature']}
    assert client.post(base + '/story-fact-decisions', json=request).status_code == 409
    assert len(client.get(base + '/story-fact-overlaps').json()['pairs']) == 1
    request['expected_signature'] = client.get(base + '/story-fact-overlaps').json()['pairs'][0]['signature']
    entity = client.post(base + '/story-entities', json={'category': 'character', 'name': 'Mira', 'known_from': 1}).json()
    assert client.post(f"/api/story-facts/{first['id']}/entities", json={'entity_id': entity['id']}).status_code == 201
    assert client.post(base + '/story-fact-decisions', json=request).status_code == 409
    request['expected_signature'] = client.get(base + '/story-fact-overlaps').json()['pairs'][0]['signature']
    assert client.post(base + '/story-fact-decisions', json=request).status_code == 200
    assert client.get(base + '/story-fact-overlaps').json()['pairs'] == []
    reviewed = client.get(base + '/story-fact-decisions').json()[0]
    assert client.post(base + '/story-fact-decisions', json={**request, 'decision': 'dismiss'}).status_code == 200
    url = base + f"/story-fact-decisions/{reviewed['id']}"
    assert client.delete(url, params={'expected_signature': reviewed['signature'], 'expected_decision': reviewed['decision']}).status_code == 409
    assert client.delete(url, params={'expected_signature': reviewed['signature'], 'expected_decision': 'dismiss'}).status_code == 204


def test_overlap_review_serializes_fact_edits(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    import time
    from backend.api import main
    from backend.models import StoryFact

    novel = client.post('/api/novels', json={'title': 'Review race'}).json()
    base = f"/api/novels/{novel['id']}"
    payload = {'category': 'appearance', 'subject': 'Mira', 'content': 'Blue cloak', 'start_chapter': 1}
    first = client.post(base + '/story-facts', json=payload).json()
    second = client.post(base + '/story-facts', json={**payload, 'content': 'Red cloak'}).json()
    signature = client.get(base + '/story-fact-overlaps').json()['pairs'][0]['signature']
    entered, release, edit_started = Event(), Event(), Event()
    original = main.require
    def pause_review(db, model, item_id):
        result = original(db, model, item_id)
        if model is StoryFact and item_id == first['id'] and not entered.is_set():
            entered.set()
            assert release.wait(5)
        return result
    monkeypatch.setattr(main, 'require', pause_review)
    def edit_fact():
        edit_started.set()
        return client.put(f"/api/story-facts/{first['id']}", json={**payload, 'content': 'Green cloak', 'expected_revision': first['revision']})
    with ThreadPoolExecutor(max_workers=2) as pool:
        review = pool.submit(client.post, base + '/story-fact-decisions', json={'first_id': first['id'], 'second_id': second['id'], 'expected_signature': signature, 'decision': 'dismiss'})
        assert entered.wait(5)
        edit = pool.submit(edit_fact)
        try:
            assert edit_started.wait(5)
            time.sleep(.1)
            assert not edit.done()
        finally:
            release.set()
        assert review.result(timeout=5).status_code == 200
        assert edit.result(timeout=5).status_code == 200
    assert len(client.get(base + '/story-fact-overlaps').json()['pairs']) == 1


def test_overlap_review_version_detects_concurrent_and_reverted_decisions(client):
    novel = client.post('/api/novels', json={'title': 'Review versions'}).json()
    base = f"/api/novels/{novel['id']}"
    payload = {'category': 'appearance', 'subject': 'Mira', 'content': 'Blue cloak', 'start_chapter': 1}
    first = client.post(base + '/story-facts', json=payload).json()
    second = client.post(base + '/story-facts', json={**payload, 'content': 'Red cloak'}).json()
    pair = client.get(base + '/story-fact-overlaps').json()['pairs'][0]
    request = {'first_id': first['id'], 'second_id': second['id'], 'decision': 'dismiss',
               'expected_signature': pair['signature'], 'expected_review_version': pair['review_version']}
    initial = client.post(base + '/story-fact-decisions', json=request).json()
    assert initial['revision'] == 0
    assert client.post(base + '/story-fact-decisions', json=request).status_code == 409
    # Legacy clients may still modify a decision without an expected version.
    legacy = {key: value for key, value in request.items() if key != 'expected_review_version'}
    assert client.post(base + '/story-fact-decisions', json={**legacy, 'decision': 'retain_both'}).status_code == 200
    current = client.post(base + '/story-fact-decisions', json=legacy).json()
    assert current['decision'] == initial['decision'] and current['revision'] == 2
    url = base + f"/story-fact-decisions/{initial['id']}"
    stale = {'expected_signature': initial['signature'], 'expected_decision': initial['decision'], 'expected_revision': initial['revision']}
    assert client.delete(url, params=stale).status_code == 409
    assert client.delete(url, params={**stale, 'expected_revision': current['revision']}).status_code == 204
    assert client.post(base + '/story-fact-decisions', json=request).status_code == 409
    reopened = client.get(base + '/story-fact-overlaps').json()['pairs'][0]
    assert client.post(base + '/story-fact-decisions', json={**request, 'expected_review_version': reopened['review_version']}).status_code == 200


def test_reviewed_corrections_respect_chapter_ranges_and_novel_scope(client):
    """A long-running story can correct a state without leaking future facts."""
    novel = client.post('/api/novels', json={'title': 'Chronology'}).json()
    other = client.post('/api/novels', json={'title': 'Other world'}).json()
    base = f"/api/novels/{novel['id']}"
    chapters = {}
    for number in (1, 50, 100, 200):
        response = client.post(base + '/chapters', json={
            'title': f'Chapter {number}', 'number': number, 'text': 'Mira returned.'})
        assert response.status_code == 201
        chapters[number] = response.json()
    original = client.post(base + '/story-facts', json={
        'category': 'injury', 'subject': 'Mira', 'content': 'Injured arm',
        'start_chapter': 1, 'end_chapter': 99})
    corrected = client.post(base + '/story-facts', json={
        'category': 'injury', 'subject': 'Mira', 'content': 'Healed arm',
        'start_chapter': 100})
    assert original.status_code == corrected.status_code == 201
    assert client.post(f"/api/novels/{other['id']}/story-facts", json={
        'category': 'injury', 'subject': 'Mira', 'content': 'Foreign spoiler',
        'start_chapter': 1}).status_code == 201
    def contents(number):
        result = client.get(f"/api/chapters/{chapters[number]['id']}/story-context")
        assert result.status_code == 200
        return [item['content'] for item in result.json()]
    assert contents(1) == contents(50) == ['Injured arm']
    assert contents(100) == contents(200) == ['Healed arm']
    saved = corrected.json()
    response = client.put(f"/api/story-facts/{saved['id']}", json={
        'category': 'injury', 'subject': 'Mira', 'content': 'Scarred arm',
        'start_chapter': 100, 'expected_revision': saved['revision']})
    assert response.status_code == 200
    assert contents(50) == ['Injured arm']
    assert contents(100) == contents(200) == ['Scarred arm']


def test_ambiguous_entity_names_do_not_promote_linked_facts(client):
    novel=client.post('/api/novels',json={'title':'Ambiguous continuity'}).json()['id']
    base=f'/api/novels/{novel}'
    chapter=client.post(base+'/chapters',json={'title':'One','number':1,'text':'Rook arrived.'}).json()
    entity=client.post(base+'/story-entities',json={'category':'character','name':'Rook','known_from':1}).json()
    fact=client.post(base+'/story-facts',json={'category':'ability','subject':'Hidden identity','content':'Can fly','start_chapter':1}).json()
    assert client.post(f"/api/story-facts/{fact['id']}/entities",json={'entity_id':entity['id']}).status_code==201
    for index in range(12):
        assert client.post(base+'/story-facts',json={'category':'event','subject':'Other','content':f'Other event {index}','start_chapter':1}).status_code==201
    url=f"/api/chapters/{chapter['id']}/story-context"
    assert client.get(url).json()[0]['content']=='Can fly'
    # A future entity with the same name must not affect earlier chapters.
    assert client.post(base+'/story-entities',json={'category':'location','name':'Rook','known_from':3}).status_code==201
    assert client.get(url).json()[0]['content']=='Can fly'
    # A chapter-known second entity makes the name ambiguous; do not promote
    # either entity's linked facts just because the shared name appears.
    assert client.post(base+'/story-entities',json={'category':'object','name':'Rook','known_from':1}).status_code==201
    context=client.get(url).json()
    assert len(context)==12 and all(item['content']!='Can fly' for item in context)
