"""Create private, bounded copies of approved local job inputs."""
from pathlib import Path

MAX_INPUT_BYTES = 50 * 1024 * 1024


def copy_snapshot_paths(root: Path, target: Path, paths: dict[str, str], check_cancel=None) -> dict[str, str]:
    """Copy inputs for subsequent hash verification; never trust the original afterward."""
    root = root.resolve()
    target.mkdir(parents=True, exist_ok=True)
    if not target.resolve().is_relative_to(root):
        raise ValueError('Asset copy directory is unavailable')
    copies, by_path = {}, {}
    for index, (key, relative) in enumerate(paths.items()):
        try:
            source = (root / relative).resolve()
            if not source.is_relative_to(root) or not source.is_file():
                raise ValueError('A saved asset is unavailable')
            if source in by_path:
                copies[key] = by_path[source]
                continue
            destination = target / f'{index}{source.suffix.lower()}'
            with source.open('rb') as reader, destination.open('xb') as writer:
                size = 0
                while chunk := reader.read(1024 * 1024):
                    if check_cancel: check_cancel()
                    size += len(chunk)
                    if size > MAX_INPUT_BYTES:
                        raise ValueError('A saved asset exceeds the 50 MB input limit')
                    writer.write(chunk)
            if check_cancel: check_cancel()
            copies[key] = str(destination.relative_to(root))
            by_path[source] = copies[key]
        except InterruptedError:
            raise
        except (OSError, TypeError) as exc:
            raise ValueError('A saved asset is unavailable') from exc
    return copies
