"""Force tests onto an isolated database and disable paid providers before import."""
import os
import tempfile
import pytest

os.environ['NOVELSTUDIO_STORAGE'] = tempfile.mkdtemp(prefix='novelstudio-tests-')
os.environ['DIRECTOR_PROVIDER'] = 'mock'
os.environ['CONTINUITY_PROVIDER'] = 'mock'
os.environ['IMAGE_PROVIDER'] = 'mock'
os.environ.pop('DATABASE_URL', None)
os.environ.pop('OPENAI_API_KEY', None)
os.environ.pop('RUNPOD_API_KEY', None)

@pytest.fixture(scope='session')
def client():
    from fastapi.testclient import TestClient
    from backend.api.main import app
    from backend.database.db import Base, engine
    Base.metadata.create_all(engine)
    with TestClient(app) as test_client:
        yield test_client

@pytest.fixture(autouse=True)
def block_external_network(monkeypatch):
    import ipaddress
    import socket
    original = socket.socket.connect
    def guarded(sock, address):
        if isinstance(address, tuple):
            host = address[0]
            try: local = ipaddress.ip_address(host).is_loopback
            except ValueError: local = host == 'localhost'
            if not local: raise RuntimeError('External network access is disabled during tests')
        return original(sock, address)
    monkeypatch.setattr(socket.socket, 'connect', guarded)
