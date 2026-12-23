"""Persistence boundaries use isolated storage and never call a paid provider."""

import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from config.settings import settings
from engines.assessment import AssessmentEngine
from engines.evidence import EvidenceEngine
from engines.evidence_mapping import EvidenceMapper
from engines.research import ResearchEngine


RID = "a" * 32


@pytest.fixture(params=["research", "evidence", "mapping", "assessment"])
def persistence(request, tmp_path, monkeypatch):
    """Save methods validate identity; stage validators validate full content."""
    monkeypatch.setattr(type(settings), "storage_dir", property(lambda self: tmp_path))
    report = dict(research_id=RID, text="Dữ liệu tiếng Việt", publication_approved=False)
    if request.param == "research":
        save = ResearchEngine().save_report
        path = tmp_path / "research" / f"{RID}.json"
    else:
        report["batch_id"] = 1
        engines = {
            "evidence": (EvidenceEngine().save_evidence_report, "evidence"),
            "mapping": (EvidenceMapper().save_report, "mapped"),
            "assessment": (AssessmentEngine().save_report, "assessment"),
        }
        save, directory = engines[request.param]
        path = tmp_path / "verification" / directory / RID / "batch_001.json"
    return save, report, path


def test_direct_save_roundtrip_and_no_overwrite(persistence):
    save, report, path = persistence
    assert save(report) == path
    assert json.loads(path.read_bytes()) == report
    before = path.read_bytes(), path.stat().st_mtime_ns
    with pytest.raises(FileExistsError):
        save(dict(report, text="Must not replace the original"))
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert list(path.parent.iterdir()) == [path]


def test_direct_save_never_replaces_corrupt_checkpoint(persistence):
    save, report, path = persistence
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"{broken")
    with pytest.raises(FileExistsError):
        save(report)
    assert path.read_bytes() == b"{broken"


@pytest.mark.parametrize("research_id", ["../escape", "A" * 32, "a" * 31, " " + RID, RID + "\n", None, 123])
def test_direct_save_rejects_invalid_identity(persistence, research_id):
    save, report, path = persistence
    with pytest.raises(ValueError):
        save(dict(report, research_id=research_id))
    assert not path.exists()
    assert not list(settings.storage_dir.rglob("*.json"))


@pytest.mark.parametrize("batch_id", [True, 0, -1, 1.5, "1", None])
@pytest.mark.parametrize("persistence", ["evidence", "mapping", "assessment"], indirect=True)
def test_direct_save_rejects_invalid_batch(persistence, batch_id):
    save, report, path = persistence
    with pytest.raises(ValueError):
        save(dict(report, batch_id=batch_id))
    assert not list(settings.storage_dir.rglob("*.json"))


def test_direct_save_rejects_symlink_parent(persistence, tmp_path):
    save, report, path = persistence
    outside = tmp_path / "outside"
    outside.mkdir()
    path.parent.parent.mkdir(parents=True, exist_ok=True)
    # ResearchEngine eagerly creates research/, which is empty at this point.
    if path.parent.exists():
        path.parent.rmdir()
    path.parent.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        save(report)
    assert not list(outside.iterdir())


def test_direct_save_rejects_dangling_target_symlink(persistence, tmp_path):
    save, report, path = persistence
    path.parent.mkdir(parents=True, exist_ok=True)
    missing = tmp_path / "missing.json"
    path.symlink_to(missing)
    with pytest.raises(FileExistsError):
        save(report)
    assert path.is_symlink()
    assert not missing.exists()


def test_direct_save_competing_publication_is_not_overwritten(persistence, monkeypatch):
    save, report, path = persistence
    real_replace, real_link = Path.replace, os.link
    competitor = b'{"existing":"concurrent checkpoint"}'

    def publish_competitor(target):
        if Path(target) == path:
            path.write_bytes(competitor)

    def replace(source, target):
        publish_competitor(target)
        return real_replace(source, target)

    def link(source, target, *args, **kwargs):
        publish_competitor(target)
        return real_link(source, target, *args, **kwargs)

    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr(os, "link", link)
    with pytest.raises(FileExistsError):
        save(report)
    assert path.read_bytes() == competitor
    assert list(path.parent.iterdir()) == [path]


def test_direct_save_publish_failure_can_retry(persistence, monkeypatch):
    save, report, path = persistence
    real_link = os.link
    monkeypatch.setattr(os, "link", Mock(side_effect=OSError("simulated publish failure")))
    with pytest.raises(OSError, match="simulated publish failure"):
        save(report)
    assert not path.exists()
    assert not list(path.parent.iterdir())
    monkeypatch.setattr(os, "link", real_link)
    assert save(report) == path
    assert json.loads(path.read_bytes()) == report


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_direct_save_rejects_nonfinite_json(persistence, value):
    save, report, path = persistence
    with pytest.raises(ValueError):
        save(dict(report, invalid=value))
    assert not path.exists()


def test_direct_save_file_fsync_failure_can_retry(persistence, monkeypatch):
    save, report, path = persistence
    real_fsync = os.fsync
    monkeypatch.setattr(os, "fsync", Mock(side_effect=OSError("simulated sync failure")))
    with pytest.raises(OSError, match="simulated sync failure"):
        save(report)
    assert not path.exists()
    assert not list(path.parent.iterdir())
    monkeypatch.setattr(os, "fsync", real_fsync)
    assert save(report) == path


def test_direct_save_directory_sync_failure_preserves_published_checkpoint(persistence, monkeypatch):
    save, report, path = persistence
    real_fsync = os.fsync
    calls = 0

    def fail_directory_sync(fd):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("simulated directory sync failure")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", fail_directory_sync)
    with pytest.raises(OSError, match="simulated directory sync failure"):
        save(report)
    original = path.read_bytes()
    assert json.loads(original) == report
    assert list(path.parent.iterdir()) == [path]
    monkeypatch.setattr(os, "fsync", real_fsync)
    with pytest.raises(FileExistsError):
        save(report)
    assert path.read_bytes() == original


def test_research_run_collision_preserves_report_without_another_api_call(tmp_path, monkeypatch):
    """Run the real research engine with only its external provider replaced."""
    import engines.research as module
    from tests.test_research_engine import make_response

    monkeypatch.setattr(type(settings), "storage_dir", property(lambda self: tmp_path))
    monkeypatch.setattr(module, "uuid4", lambda: Mock(hex=RID))
    provider = Mock()
    provider.__enter__ = Mock(return_value=provider)
    provider.__exit__ = Mock(return_value=False)
    provider.research.return_value = make_response()
    monkeypatch.setattr(module, "get_llm_provider", lambda: provider)
    engine = ResearchEngine()
    path = engine.run("Đại dương", 600)
    original = path.read_bytes()
    report = engine.build_report("Chủ đề khác", 600, make_response())
    with pytest.raises(FileExistsError):
        engine.save_report(report)
    assert path.read_bytes() == original
    provider.research.assert_called_once()