
import json

from copy import deepcopy

import pytest

from engines.evidence_mapping import EvidenceMapper
from engines.source_quality import SourceQualityEngine

from engines.verification_checkpoint import (
    CheckpointInspector,
)

from engines.verification_source_quality_validator import (
    SourceQualityCheckpointValidator,
)

from engines.verification_checkpoint_validator import (
    StaleCheckpointError,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
)


pytest_plugins = (
    "tests.test_verification_evidence_validator",
)

RID = "a" * 32


@pytest.fixture
def validator(tmp_path):

    return SourceQualityCheckpointValidator(
        inspector=CheckpointInspector(
            storage_dir=tmp_path,
        ),
        batch_size=5,
    )


@pytest.fixture
def mapped(evidence):

    return json.loads(
        json.dumps(
            EvidenceMapper().map_report(
                deepcopy(evidence)
            )
        )
    )


@pytest.fixture
def quality(mapped):

    return SourceQualityEngine().assess_report(
        deepcopy(mapped)
    )


def write_checkpoint(
    validator,
    stage,
    payload,
):

    path = validator.inspector.get_checkpoint_path(
        RID,
        stage,
        1,
    )

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        json.dumps(payload),
        encoding="utf-8",
    )

    return path


def mock_valid_mapping(
    validator,
    monkeypatch,
    mapped,
):

    write_checkpoint(
        validator,
        PipelineStage.MAPPING,
        mapped,
    )

    checkpoint = validator.inspector.inspect_checkpoint(
        RID,
        PipelineStage.MAPPING,
        1,
    )

    checkpoint = validator.update_status(
        checkpoint,
        CheckpointStatus.VALID,
        "Mock mapping dependency",
    )

    monkeypatch.setattr(
        validator,
        "validate_mapping",
        lambda research_id, batch_id: checkpoint,
    )


def test_valid_payload(validator, quality):

    validator.validate_quality_payload(
        quality
    )


def test_valid_dependency(
    validator,
    quality,
    mapped,
):

    validator.validate_quality_dependency(
        quality,
        mapped,
    )


def test_strip_metadata(
    validator,
    quality,
    mapped,
):

    assert (
        validator.strip_quality_metadata(quality)
        == mapped
    )


def test_no_input_mutation(
    validator,
    quality,
    mapped,
):

    before_quality = deepcopy(quality)
    before_mapped = deepcopy(mapped)

    validator.validate_quality_payload(quality)

    validator.validate_quality_dependency(
        quality,
        mapped,
    )

    assert quality == before_quality
    assert mapped == before_mapped


@pytest.mark.parametrize(
    "field,value",
    [
        ("content_verified", True),
        ("content_verified", 0),
        ("destination_verified", True),
        ("destination_verified", None),
        ("peer_review_verified", True),
        ("peer_review_verified", "false"),
        ("review_priority", "invalid"),
        ("domain_origin", "invalid"),
        ("category", ""),
        ("domain", 123),
        ("flags", "invalid"),
        ("flags", ["duplicate", "duplicate"]),
    ],
)
def test_invalid_source_quality(
    validator,
    quality,
    field,
    value,
):

    quality["sources"][0]["quality"][field] = value

    with pytest.raises(ValueError):

        validator.validate_quality_payload(
            quality
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("method", "manual"),
        ("version", "2.0"),
        ("source_count", True),
        ("source_count", 999),
        ("unknown_source_count", -1),
        ("content_verified_count", 1),
        ("destination_verified_count", 1),
        ("categories", {"unknown": 999}),
        ("priorities", {"high": True}),
    ],
)
def test_invalid_summary(
    validator,
    quality,
    field,
    value,
):

    quality["source_quality"][field] = value

    with pytest.raises(ValueError):

        validator.validate_quality_payload(
            quality
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("independent_verification", True),
        ("independent_verification", 0),
        ("source_count", 999),
        ("categories", {"unknown": 999}),
        ("priorities", {"high": 999}),
        ("flagged_sources", [{"source_id": 999}]),
    ],
)
def test_invalid_profile(
    validator,
    quality,
    field,
    value,
):

    quality["claims"][0]["source_profile"][field] = value

    with pytest.raises(ValueError):

        validator.validate_quality_payload(
            quality
        )


def test_missing_quality_metadata(
    validator,
    quality,
):

    del quality["sources"][0]["quality"]

    with pytest.raises(ValueError):

        validator.validate_quality_payload(
            quality
        )


def test_missing_profile(
    validator,
    quality,
):

    del quality["claims"][0]["source_profile"]

    with pytest.raises(ValueError):

        validator.validate_quality_payload(
            quality
        )


def test_missing_summary(
    validator,
    quality,
):

    del quality["source_quality"]

    with pytest.raises(ValueError):

        validator.validate_quality_payload(
            quality
        )


def test_changed_classification(
    validator,
    quality,
):

    quality["sources"][0]["quality"][
        "category"
    ] = "unexpected_category"

    with pytest.raises(ValueError):

        validator.validate_quality_payload(
            quality
        )


def test_changed_quality_flags(
    validator,
    quality,
):

    quality["sources"][0]["quality"][
        "flags"
    ].append("unexpected_flag")

    with pytest.raises(ValueError):

        validator.validate_quality_payload(
            quality
        )


def test_invalid_mapping_content(
    validator,
    quality,
):

    quality["offset_unit"] = "bytes"

    with pytest.raises(ValueError):

        validator.validate_quality_payload(
            quality
        )


def test_unsafe_verification_status(
    validator,
    quality,
):

    quality["verification_status"] = "approved"

    with pytest.raises(ValueError):

        validator.validate_quality_payload(
            quality
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("research_id", "b" * 32),
        ("batch_id", 2),
        ("topic", "Changed topic"),
        ("claim_ids", [999]),
        ("created_at", "2026-01-01T00:00:00+00:00"),
    ],
)
def test_stale_dependency(
    validator,
    quality,
    mapped,
    field,
    value,
):

    quality[field] = value

    with pytest.raises(StaleCheckpointError):

        validator.validate_quality_dependency(
            quality,
            mapped,
        )


def test_missing_checkpoint(validator):

    result = validator.validate_source_quality(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.MISSING


def test_missing_dependency(
    validator,
    quality,
):

    write_checkpoint(
        validator,
        PipelineStage.SOURCE_QUALITY,
        quality,
    )

    result = validator.validate_source_quality(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.PRESENT


def test_invalid_checkpoint(
    validator,
    quality,
):

    quality["sources"][0]["quality"][
        "content_verified"
    ] = True

    write_checkpoint(
        validator,
        PipelineStage.SOURCE_QUALITY,
        quality,
    )

    result = validator.validate_source_quality(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.INVALID


def test_valid_checkpoint(
    validator,
    monkeypatch,
    quality,
    mapped,
):

    mock_valid_mapping(
        validator,
        monkeypatch,
        mapped,
    )

    write_checkpoint(
        validator,
        PipelineStage.SOURCE_QUALITY,
        quality,
    )

    result = validator.validate_source_quality(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.VALID


def test_stale_checkpoint(
    validator,
    monkeypatch,
    quality,
    mapped,
):

    mock_valid_mapping(
        validator,
        monkeypatch,
        mapped,
    )

    quality["created_at"] = (
        "2026-01-01T00:00:00+00:00"
    )

    write_checkpoint(
        validator,
        PipelineStage.SOURCE_QUALITY,
        quality,
    )

    result = validator.validate_source_quality(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.STALE


def test_checkpoint_immutability(
    validator,
    monkeypatch,
    quality,
    mapped,
):

    mock_valid_mapping(
        validator,
        monkeypatch,
        mapped,
    )

    path = write_checkpoint(
        validator,
        PipelineStage.SOURCE_QUALITY,
        quality,
    )

    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns

    first = validator.validate_source_quality(
        RID,
        1,
    )

    second = validator.validate_source_quality(
        RID,
        1,
    )

    assert first.status == CheckpointStatus.VALID
    assert first == second

    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime
