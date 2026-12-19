"""Test isolation helpers without starting Docker."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from scripts import compose_smoke


def test_smoke_requests_use_selected_api_port(monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
        def log_message(self, *args):
            pass
    server = HTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setattr(compose_smoke, 'API', f'http://127.0.0.1:{server.server_port}/api')
        assert compose_smoke.json_request('/health') == {'status': 'ok'}
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
