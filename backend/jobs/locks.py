"""Cancellation-aware keyed locks for shared local cache entries.

The worker supervisor is the only process allowed to execute jobs. These locks
coordinate its job threads and prevent partial cache files from colliding.
"""
from contextlib import contextmanager
from threading import Lock
from pathlib import Path
import time
from .single_worker import exclusive_worker, WorkerAlreadyRunning

_guard=Lock()
_entries: dict[str, tuple[Lock, int]]={}

@contextmanager
def cache_lock(path: Path, check_cancel=lambda:None):
    key=str(path.resolve())
    with _guard:
        lock, count=_entries.get(key,(Lock(),0))
        _entries[key]=(lock,count+1)
    acquired=False
    try:
        while not acquired:
            check_cancel()
            acquired=lock.acquire(timeout=0.2)
        check_cancel()
        yield
    finally:
        if acquired: lock.release()
        with _guard:
            current, count=_entries[key]
            if count==1: del _entries[key]
            else: _entries[key]=(current,count-1)


@contextmanager
def cross_process_cache_lock(directory: Path, check_cancel=lambda:None):
    """Serialize one cache key across API and worker on the shared volume."""
    manager = None
    try:
        while manager is None:
            check_cancel()
            candidate = exclusive_worker(directory)
            try: candidate.__enter__()
            except WorkerAlreadyRunning:
                time.sleep(.2)
            else: manager = candidate
        check_cancel()
        yield
    finally:
        if manager is not None: manager.__exit__(None,None,None)
