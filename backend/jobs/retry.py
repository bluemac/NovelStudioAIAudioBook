"""Retry only explicitly idempotent provider reads, never generation submits."""
import httpx

def retryable_read_error(exc):
    return isinstance(exc,(httpx.TimeoutException,httpx.NetworkError)) or (
        isinstance(exc,httpx.HTTPStatusError) and (exc.response.status_code==429 or exc.response.status_code>=500))

def safe_read(call, check_cancel, sleep, message, attempts=3):
    for attempt in range(attempts):
        check_cancel()
        try: return call()
        except (httpx.TimeoutException,httpx.NetworkError,httpx.HTTPStatusError) as exc:
            if not retryable_read_error(exc): raise
            if attempt==attempts-1: raise RuntimeError(message) from exc
            check_cancel();sleep(2**attempt);check_cancel()
    raise AssertionError('unreachable')
