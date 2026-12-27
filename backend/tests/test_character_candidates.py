"""Offline candidate detection and bulk character creation."""
from backend.services.character_candidates import extract_candidates


def test_candidates_use_repeated_names_and_are_suggestions():
    text='Ren watched Klein. Klein raised his hand and Ren turned. Ren called to Luna, and Luna waved. The arena was silent.'
    candidates=extract_candidates(text)
    assert {'Ren','Klein','Luna'} <= {c['name'] for c in candidates}
    assert 'The' not in {c['name'] for c in candidates}
    assert {c['name'] for c in extract_candidates("Ren saw Klein's hand. Klein's lion faced Ren.")} == {'Ren','Klein'}


def test_candidate_import_assigns_voices_and_skips_existing_names(client):
    novel=client.post('/api/novels',json={'title':'Character detection'}).json()['id']
    text='Ren watched Klein. Klein looked at Ren. Luna waved to Ren and Klein.'
    result=client.post(f'/api/novels/{novel}/character-candidates',json={'text':text})
    assert result.status_code==200 and {'Ren','Klein'} <= {c['name'] for c in result.json()}
    url=f'/api/novels/{novel}/character-candidates/import'
    first=client.post(url,json={'names':[{'name':'Ren'},{'name':'Klein'}]})
    assert first.status_code==200 and len(first.json()['added'])==2
    voices=client.get(f'/api/novels/{novel}/characters').json()
    assert len(voices)==2 and voices[0]['voice_id']!=voices[1]['voice_id']
    again=client.post(url,json={'names':[{'name':'ren'},{'name':'Klein'}]})
    assert again.status_code==200 and not again.json()['added'] and len(again.json()['skipped'])==2
    assert all(c['already_exists'] for c in client.post(f'/api/novels/{novel}/character-candidates',json={'text':text}).json() if c['name'] in ('Ren','Klein'))
