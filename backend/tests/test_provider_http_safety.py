import httpx
import pytest
from backend.providers.http_safety import bounded_json_request


def test_control_response_is_bounded_during_stream_and_not_retried():
    calls=[];reads=[]
    class Body(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(30): reads.append(1);yield b'x'*100_000
    def handler(request):
        calls.append(request)
        assert request.headers['accept-encoding']=='identity'
        return httpx.Response(200,stream=Body())
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError,match='too large'):
            bounded_json_request(client,'POST','http://localhost/prompt',json={'prompt':{}})
    assert len(calls)==1 and len(reads)==21


def test_control_response_rejects_compression_and_observes_cancellation():
    class Body(httpx.SyncByteStream):
        def __iter__(self): pytest.fail('Compressed body must not be read')
    with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,headers={'content-encoding':'gzip'},stream=Body()))) as client:
        with pytest.raises(RuntimeError,match='uncompressed HTTP'):
            bounded_json_request(client,'GET','http://localhost/history')
    def cancel(): raise InterruptedError('Cancelled by user')
    with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,stream=httpx.ByteStream(b'{}')))) as client:
        with pytest.raises(InterruptedError): bounded_json_request(client,'GET','http://localhost/history',cancel)
