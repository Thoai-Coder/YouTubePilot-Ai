"""Legacy entrypoints must also preserve checkpoints; all writes use test copies."""

import json
import shutil
import sys
from unittest.mock import Mock

import pytest

from engines.verification_models import ClaimNormalizationResult
from engines.verification_execution_planner import ExecutionPlanner
from engines.verification_pipeline_models import CheckpointStatus, PipelineStage
from tests.test_phase2_acceptance import RID, isolated


@pytest.mark.parametrize("existing", ["valid", "missing", "invalid"])
def test_normalization_permission_and_existing_checkpoint(isolated, monkeypatch, existing):
    from tools import check_normalization as tool

    root, validator = isolated
    path = validator.inspector.get_checkpoint_path(RID, PipelineStage.NORMALIZATION)
    if existing == "missing":
        shutil.rmtree(root / "verification")
    elif existing == "invalid":
        path.write_bytes(b"{broken")
    original = path.read_bytes() if path.exists() else None
    provider = Mock(side_effect=AssertionError("No API without permission"))
    monkeypatch.setattr("engines.verification.get_llm_provider", provider)
    monkeypatch.setattr(sys, "argv", ["check_normalization", "--research-id", RID])
    if existing == "valid":
        tool.main()
    else:
        with pytest.raises(PermissionError if existing == "missing" else ValueError):
            tool.main()
    assert (path.read_bytes() if path.exists() else None) == original
    provider.assert_not_called()


def test_normalization_creates_valid_checkpoint_with_mocked_ai(isolated, monkeypatch):
    from tools import check_normalization as tool
    from engines.verification import VerificationEngine

    root, validator = isolated
    path = validator.inspector.get_checkpoint_path(RID, PipelineStage.NORMALIZATION)
    data = json.loads(path.read_bytes())
    fields = ("text", "candidate_ids", "category", "priority", "search_query")
    result = ClaimNormalizationResult.model_validate(dict(
        claims=[{key: row[key] for key in fields} for row in data["claims"]],
        discarded_candidate_ids=data["discarded_candidate_ids"],
    ))
    shutil.rmtree(root / "verification")
    ai = Mock(return_value=result)
    monkeypatch.setattr(VerificationEngine, "normalize_claims", ai)
    monkeypatch.setattr(sys, "argv", ["check_normalization", "--research-id", RID, "--allow-api"])
    tool.main()
    assert validator.validate_normalization(RID).status == CheckpointStatus.VALID
    original = path.read_bytes()
    tool.main()
    assert path.read_bytes() == original
    ai.assert_called_once()


@pytest.mark.parametrize("stage", [PipelineStage.SOURCE_QUALITY, PipelineStage.ASSESSMENT_INPUT])
@pytest.mark.parametrize("competitor", [False, True])
def test_legacy_batch_tools_publish_without_replacement(isolated, monkeypatch, stage, competitor):
    import engines.engine_checkpoint_store as store
    from tools import check_source_quality, check_assessment_input

    root, validator = isolated
    path = validator.inspector.get_checkpoint_path(RID, stage, 1)
    path.unlink()
    original_link = store.AtomicCheckpointWriter.write
    sentinel = b'{"existing":"concurrent checkpoint"}'

    def publish(target, payload):
        if competitor:
            path.write_bytes(sentinel)
        return original_link(target, payload)

    monkeypatch.setattr(store.AtomicCheckpointWriter, "write", publish)
    monkeypatch.setattr(sys, "argv", ["legacy-check", "--research-id", RID, "--batch", "1"])
    tool = check_source_quality if stage == PipelineStage.SOURCE_QUALITY else check_assessment_input
    if competitor:
        with pytest.raises(FileExistsError):
            tool.main()
        assert path.read_bytes() == sentinel
    else:
        tool.main()
        assert ExecutionPlanner(validator).validate_checkpoint(RID, stage, 1).status == CheckpointStatus.VALID
        original = path.read_bytes()
        if stage == PipelineStage.SOURCE_QUALITY:
            with pytest.raises(FileExistsError):
                tool.main()
        else:
            tool.main()
        assert path.read_bytes() == original
    assert not list(path.parent.glob("*.tmp"))