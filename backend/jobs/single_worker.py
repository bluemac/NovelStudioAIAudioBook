"""Hold an OS-level advisory lock while the single supported worker is alive.

The lock is tied to an open file descriptor, so a process exit releases it even
if the database has not been updated. All workers must share the same local
storage volume. Network filesystems and multiple hosts are not supported.
"""
from contextlib import contextmanager
import errno
from pathlib import Path

class WorkerAlreadyRunning(RuntimeError): pass

@contextmanager
def exclusive_worker(root: Path):
    root.mkdir(parents=True,exist_ok=True)
    with (root / '.worker.lock').open('a+b') as handle:
        handle.seek(0,2)
        if handle.tell() == 0:
            handle.write(b'\0');handle.flush()
        handle.seek(0)
        try:
            if __import__('os').name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise WorkerAlreadyRunning('Another NovelStudio worker owns this storage volume') from exc
            raise
        try:
            yield
        finally:
            handle.seek(0)
            if __import__('os').name == 'nt':
                msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(handle.fileno(),fcntl.LOCK_UN)
