import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import pytest
from engines.verification_checkpoint_writer import AtomicCheckpointWriter


def test_roundtrip(tmp_path):
    p = tmp_path / "nested" / "checkpoint.json"
    data = {"text": "Tiếng Việt", "items": [1, 2]}
    assert AtomicCheckpointWriter.write(p, data) == p
    assert json.loads(p.read_text()) == data
    assert p.stat().st_mode & 0o777 == 0o600
    assert list(p.parent.iterdir()) == [p]


def test_no_overwrite(tmp_path):
    p = tmp_path / "checkpoint.json"
    p.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        AtomicCheckpointWriter.write(p, {})
    assert p.read_bytes() == b"original"


@pytest.mark.parametrize("payload", [[], None, {"x": float("nan")}, {"x": float("inf")}, {"x": object()}])
def test_invalid_payload(tmp_path, payload):
    p = tmp_path / "checkpoint.json"
    with pytest.raises((TypeError, ValueError)):
        AtomicCheckpointWriter.write(p, payload)
    assert not list(tmp_path.iterdir())


def test_dangling_symlink(tmp_path):
    p = tmp_path / "checkpoint.json"
    p.symlink_to(tmp_path / "missing")
    with pytest.raises(FileExistsError):
        AtomicCheckpointWriter.write(p, {})
    assert p.is_symlink()


def test_link_failure_cleanup(tmp_path):
    p = tmp_path / "checkpoint.json"
    with patch("os.link", side_effect=OSError("simulated")):
        with pytest.raises(OSError):
            AtomicCheckpointWriter.write(p, {})
    assert not list(tmp_path.iterdir())


def test_concurrent_writers(tmp_path):
    p = tmp_path / "checkpoint.json"
    def attempt(i):
        try:
            AtomicCheckpointWriter.write(p, {"winner": i})
            return i
        except FileExistsError:
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:
        winners = [i for i in pool.map(attempt, range(16)) if i is not None]
    assert len(winners) == 1
    assert json.loads(p.read_text()) == {"winner": winners[0]}
    assert list(tmp_path.iterdir()) == [p]
