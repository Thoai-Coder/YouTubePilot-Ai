import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


class AtomicCheckpointWriter:
    """Publish a complete JSON object without replacing an existing target."""

    @staticmethod
    def write(path: Path, payload: dict) -> Path:
        path = Path(path)
        if not isinstance(payload, dict):
            raise TypeError("Checkpoint payload must be a dict")
        data = (json.dumps(payload, ensure_ascii=False, indent=2,
                           allow_nan=False) + "\n").encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
        temp = None
        try:
            with NamedTemporaryFile(dir=path.parent, prefix="." + path.name,
                                    suffix=".tmp", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.link(temp, path)
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            return path
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
