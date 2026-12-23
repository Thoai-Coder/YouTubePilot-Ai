"""Linux directory lock: serialize managed writes without creating lock files."""

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
from typing import Iterator


@contextmanager
def storage_operation_lock(storage_dir: Path) -> Iterator[None]:
    fd = os.open(storage_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another operation is using this storage tree") from exc
        yield
    finally:
        os.close(fd)