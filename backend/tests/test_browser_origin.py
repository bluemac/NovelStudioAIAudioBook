import pytest
from starlette.websockets import WebSocketDisconnect
from backend.api.main import local_browser_origin, local_host_header


@pytest.mark.parametrize('origin', [
    'https://example.com', 'http://localhost.example.com', 'null',
    'http://127.0.0.1.evil.test', 'http://user@localhost:5173',
    'http://localhost:bad', 'http://localhost:99999', 'http://localhost/path',
])
def test_nonlocal_origins_are_rejected(origin):
    assert not local_browser_origin(origin)


@pytest.mark.parametrize('origin', ['http://localhost:5173', 'http://127.0.0.1:4388', 'http://[::1]:8000'])
def test_local_origins_are_accepted(origin):
    assert local_browser_origin(origin)


def test_cross_origin_mutation_is_rejected_and_local_clients_work(client):
    name='Origin guard test'
    before=client.get('/api/novels').json()
    response=client.post('/api/novels',json={'title':name},headers={'origin':'https://example.com'})
    assert response.status_code==403
    assert client.get('/api/novels').json()==before
    assert client.post('/api/novels',json={'title':name},headers={'origin':'http://localhost:4388'}).status_code==201
    assert client.post('/api/novels',json={'title':name+' CLI'}).status_code==201


def test_cross_origin_websocket_is_rejected(client):
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect('/api/ws/jobs/999999', headers={'origin':'https://example.com'}):
            pass
    assert exc.value.code==1008


@pytest.mark.parametrize('host', ['evil.example', 'localhost.evil.example', 'localhost:bad', 'localhost:0',
                                 'localhost@evil.example', 'localhost/path', 'localhost?'])
def test_nonlocal_or_invalid_host_is_rejected_without_origin(client, host):
    response = client.get('/api/health', headers={'host':host})
    assert response.status_code == 400


def test_nonlocal_websocket_host_is_rejected_without_origin(client):
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect('/api/ws/jobs/999999', headers={'host':'evil.example'}):
            pass
    assert exc.value.code == 1008


@pytest.mark.parametrize('host', ['localhost', 'localhost:5173', '127.0.0.1:8000', '[::1]:8000'])
def test_loopback_hosts_are_accepted(client, host):
    assert client.get('/api/health', headers={'host':host}).status_code == 200


def test_duplicate_host_headers_are_rejected():
    from starlette.datastructures import Headers
    assert not local_host_header(Headers(raw=[(b'host', b'localhost'), (b'host', b'evil.example')]))


def test_explicit_private_lan_address_allows_only_that_address(monkeypatch):
    from starlette.datastructures import Headers
    monkeypatch.setenv('NOVELSTUDIO_LAN_IP','192.168.1.152')
    assert local_browser_origin('http://192.168.1.152:5173')
    assert local_host_header(Headers({'host':'192.168.1.152:5173'}))
    assert not local_browser_origin('http://192.168.1.153:5173')
    monkeypatch.setenv('NOVELSTUDIO_LAN_IP','example.com')
    assert not local_browser_origin('http://example.com:5173')


def test_explicit_tailscale_host_is_scoped(monkeypatch):
    from starlette.datastructures import Headers
    monkeypatch.setenv('NOVELSTUDIO_TAILSCALE_HOST','studio.tailabc.ts.net')
    assert local_browser_origin('https://studio.tailabc.ts.net:8443')
    assert local_host_header(Headers({'host':'studio.tailabc.ts.net:8443'}))
    assert not local_browser_origin('https://other.tailabc.ts.net:8443')
    monkeypatch.setenv('NOVELSTUDIO_TAILSCALE_HOST','example.com')
    assert not local_browser_origin('https://example.com')
