"""Guard bounded binary response readers against transfer decompression bombs."""
import json


def require_identity_encoding(response, provider: str):
    if response.headers.get('content-encoding', '').strip().lower() not in ('', 'identity'):
        raise RuntimeError(f'{provider} must return an uncompressed HTTP response')


def bounded_json_request(client, method, url, check_cancel=lambda:None, **kwargs):
    """Read a small provider control response without buffering an unbounded body."""
    with client.stream(method, url, headers={'Accept-Encoding':'identity'}, **kwargs) as response:
        response.raise_for_status()
        require_identity_encoding(response, 'Local provider')
        chunks, size = [], 0
        for chunk in response.iter_bytes():
            check_cancel(); size += len(chunk)
            if size > 2_000_000: raise RuntimeError('Local provider control response is too large')
            chunks.append(chunk)
    try: result = json.loads(b''.join(chunks))
    except (ValueError, UnicodeError) as exc: raise RuntimeError('Local provider returned invalid JSON') from exc
    if not isinstance(result, dict): raise RuntimeError('Local provider returned invalid JSON')
    return result
