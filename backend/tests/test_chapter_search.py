def test_chapter_search_matches_title_and_text_with_literal_wildcards(client):
    novel = client.post('/api/novels', json={'title': 'Search'}).json()
    other = client.post('/api/novels', json={'title': 'Other'}).json()
    for number, title, text in [
        (1, 'Moonlit tower', 'A dragon awakens.'),
        (2, 'The crossing', 'A moonlit road and 50% rain.'),
        (3, 'The 50x storm', 'Nothing else.'),
    ]:
        assert client.post(f"/api/novels/{novel['id']}/chapters", json={'number': number, 'title': title, 'text': text}).status_code == 201
    client.post(f"/api/novels/{other['id']}/chapters", json={'number': 1, 'title': 'Moonlit elsewhere', 'text': 'A different novel.'})

    def numbers(query):
        response = client.get(f"/api/novels/{novel['id']}/chapters", params={'q': query})
        assert response.status_code == 200
        return [chapter['number'] for chapter in response.json()]

    assert numbers('moonlit') == [1, 2]
    assert numbers('dragon') == [1]
    assert numbers('50%') == [2]
    assert numbers('_') == []
    assert len(numbers('')) == 3
    assert client.get(f"/api/novels/{novel['id']}/chapters", params={'q': 'x' * 201}).status_code == 422
