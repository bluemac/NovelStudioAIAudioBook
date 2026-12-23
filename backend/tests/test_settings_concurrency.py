"""Revision checks prevent concurrent local settings drafts from overwriting one another."""
from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.mark.parametrize('path,first,second,key', [
    ('/api/providers/preferences', {'director':'mock'}, {'voice':'system'}, 'director'),
    ('/api/pricing/planning-rates', {'image_per_image':'0.25'}, {'image_per_image':'0.50'}, 'image_per_image'),
])
def test_settings_writes_require_current_revision_when_supplied(client, path, first, second, key):
    original = client.get(path).json()
    revision = original['revision']
    def write(payload):
        return client.put(path, json={**payload, 'expected_revision':revision})
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(write, [first, second]))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response for response in responses if response.status_code == 200).json()
    current = client.get(path).json()
    assert current['revision'] == revision + 1
    assert current[key] == winner[key]
    assert client.put(path, json={}).status_code == 200  # Legacy callers remain supported.
