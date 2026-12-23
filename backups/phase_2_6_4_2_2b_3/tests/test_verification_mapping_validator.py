
import json

from copy import deepcopy

import pytest

from engines.evidence_mapping import EvidenceMapper

from engines.verification_checkpoint import (
    CheckpointInspector,
)

from engines.verification_mapping_validator import (
    MappingCheckpointValidator,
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
def mapping_validator(tmp_path):

    return MappingCheckpointValidator(
        inspector=CheckpointInspector(
            storage_dir=tmp_path,
        ),
        batch_size=5,
    )


@pytest.fixture
def mapped(evidence):

    result = EvidenceMapper().map_report(
        deepcopy(evidence)
    )

    return json.loads(
        json.dumps(result)
    )


def write_checkpoint(
    validator,
    stage,
    payload,
    batch_id=1,
):

    path = validator.inspector.get_checkpoint_path(
        RID,
        stage,
        batch_id,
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


def mock_valid_evidence(
    validator,
    monkeypatch,
    evidence,
):

    write_checkpoint(
        validator,
        PipelineStage.EVIDENCE,
        evidence,
    )

    checkpoint = validator.inspector.inspect_checkpoint(
        RID,
        PipelineStage.EVIDENCE,
        1,
    )

    checkpoint = validator.update_status(
        checkpoint,
        CheckpointStatus.VALID,
        "Mock dependency",
    )

    monkeypatch.setattr(
        validator,
        "validate_evidence",
        lambda research_id, batch_id: checkpoint,
    )


def test_valid_payload(
    mapping_validator,
    mapped,
):

    mapping_validator.validate_mapping_payload(
        mapped
    )


def test_valid_dependency(
    mapping_validator,
    mapped,
    evidence,
):

    mapping_validator.validate_mapping_dependency(
        mapped,
        evidence,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", "2.0"),
        ("batch_id", True),
        ("topic", ""),
        ("created_at", ""),
        ("source_id_scope", "global"),
        ("offset_unit", "bytes"),
        ("claim_ids", []),
        ("claim_ids", [1, 1]),
        ("claim_ids", [2]),
        ("claims", []),
        ("sources", []),
        ("source_id_map", {}),
        ("source_id_map", {"0": 999}),
        ("source_id_map", {"0": True}),
        ("source_id_map", {"00": 0}),
        ("statistics", {}),
        ("unmapped_supports", "invalid"),
        ("verification_status", "approved"),
    ],
)
def test_invalid_fields(
    mapping_validator,
    mapped,
    field,
    value,
):

    mapped[field] = value

    with pytest.raises(ValueError):

        mapping_validator.validate_mapping_payload(
            mapped
        )


def test_duplicate_source(
    mapping_validator,
    mapped,
):

    mapped["sources"].append(
        deepcopy(mapped["sources"][0])
    )

    with pytest.raises(ValueError):

        mapping_validator.validate_mapping_payload(
            mapped
        )


def test_invalid_support_source(
    mapping_validator,
    mapped,
):

    mapped["claims"][0]["supports"][0][
        "source_ids"
    ] = [999]

    with pytest.raises(ValueError):

        mapping_validator.validate_mapping_payload(
            mapped
        )


def test_invalid_original_source(
    mapping_validator,
    mapped,
):

    mapped["claims"][0]["supports"][0][
        "original_source_ids"
    ] = [999]

    with pytest.raises(ValueError):

        mapping_validator.validate_mapping_payload(
            mapped
        )


def test_invalid_claim_source_inheritance(
    mapping_validator,
    mapped,
):

    mapped["claims"][0]["source_ids"] = []

    with pytest.raises(ValueError):

        mapping_validator.validate_mapping_payload(
            mapped
        )


def test_duplicate_support_index(
    mapping_validator,
    mapped,
):

    supports = mapped["claims"][0]["supports"]

    supports.append(
        deepcopy(supports[0])
    )

    with pytest.raises(ValueError):

        mapping_validator.validate_mapping_payload(
            mapped
        )


def test_invalid_offset(
    mapping_validator,
    mapped,
):

    support = mapped["claims"][0]["supports"][0]

    support["end_index"] = support["start_index"]

    with pytest.raises(ValueError):

        mapping_validator.validate_mapping_payload(
            mapped
        )


def test_invalid_statistics(
    mapping_validator,
    mapped,
):

    mapped["statistics"]["mapped_support_count"] += 1

    with pytest.raises(ValueError):

        mapping_validator.validate_mapping_payload(
            mapped
        )


def test_invalid_support_accounting(
    mapping_validator,
    mapped,
):

    mapped["statistics"]["original_support_count"] += 1

    with pytest.raises(ValueError):

        mapping_validator.validate_mapping_payload(
            mapped
        )


def test_invalid_evidence_status(
    mapping_validator,
    mapped,
):

    mapped["claims"][0]["evidence_status"] = "missing"

    with pytest.raises(ValueError):

        mapping_validator.validate_mapping_payload(
            mapped
        )


def test_created_at_ignored(
    mapping_validator,
    mapped,
    evidence,
):

    mapped["created_at"] = (
        "2026-12-22T01:00:00+00:00"
    )

    mapping_validator.validate_mapping_dependency(
        mapped,
        evidence,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("research_id", "b" * 32),
        ("batch_id", 2),
        ("topic", "Changed topic"),
        ("claim_ids", [2]),
    ],
)
def test_stale_identity(
    mapping_validator,
    mapped,
    evidence,
    field,
    value,
):

    mapped[field] = value

    with pytest.raises(StaleCheckpointError):

        mapping_validator.validate_mapping_dependency(
            mapped,
            evidence,
        )


def test_changed_evidence_text(
    mapping_validator,
    mapped,
    evidence,
):

    mapped["claims"][0]["evidence_text"] = (
        "Changed evidence"
    )

    with pytest.raises(
        StaleCheckpointError,
        match="rebuild mismatch",
    ):

        mapping_validator.validate_mapping_dependency(
            mapped,
            evidence,
        )


def test_changed_source_title(
    mapping_validator,
    mapped,
    evidence,
):

    mapped["sources"][0]["title"] = "Changed source"

    with pytest.raises(StaleCheckpointError):

        mapping_validator.validate_mapping_dependency(
            mapped,
            evidence,
        )


def test_changed_support_text(
    mapping_validator,
    mapped,
    evidence,
):

    mapped["claims"][0]["supports"][0]["text"] = (
        "Changed support"
    )

    with pytest.raises(StaleCheckpointError):

        mapping_validator.validate_mapping_dependency(
            mapped,
            evidence,
        )


def test_comparison_preserves_types(
    mapping_validator,
):

    assert (
        mapping_validator.canonical_json({"id": True})
        != mapping_validator.canonical_json({"id": 1})
    )


def test_comparison_does_not_mutate(
    mapping_validator,
    mapped,
):

    before = deepcopy(mapped)

    mapping_validator.comparable_payload(mapped)

    assert mapped == before


def test_missing_checkpoint(
    mapping_validator,
):

    result = mapping_validator.validate_mapping(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.MISSING


def test_missing_dependency(
    mapping_validator,
    mapped,
):

    write_checkpoint(
        mapping_validator,
        PipelineStage.MAPPING,
        mapped,
    )

    result = mapping_validator.validate_mapping(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.PRESENT


def test_invalid_checkpoint(
    mapping_validator,
    mapped,
):

    mapped["offset_unit"] = "invalid"

    write_checkpoint(
        mapping_validator,
        PipelineStage.MAPPING,
        mapped,
    )

    result = mapping_validator.validate_mapping(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.INVALID


def test_valid_checkpoint(
    mapping_validator,
    monkeypatch,
    mapped,
    evidence,
):

    mock_valid_evidence(
        mapping_validator,
        monkeypatch,
        evidence,
    )

    write_checkpoint(
        mapping_validator,
        PipelineStage.MAPPING,
        mapped,
    )

    result = mapping_validator.validate_mapping(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.VALID


def test_stale_checkpoint(
    mapping_validator,
    monkeypatch,
    mapped,
    evidence,
):

    mock_valid_evidence(
        mapping_validator,
        monkeypatch,
        evidence,
    )

    mapped["sources"][0]["title"] = "Changed"

    write_checkpoint(
        mapping_validator,
        PipelineStage.MAPPING,
        mapped,
    )

    result = mapping_validator.validate_mapping(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.STALE


def test_checkpoint_immutability(
    mapping_validator,
    monkeypatch,
    mapped,
    evidence,
):

    mock_valid_evidence(
        mapping_validator,
        monkeypatch,
        evidence,
    )

    path = write_checkpoint(
        mapping_validator,
        PipelineStage.MAPPING,
        mapped,
    )

    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns

    first = mapping_validator.validate_mapping(RID, 1)
    second = mapping_validator.validate_mapping(RID, 1)

    assert first.status == CheckpointStatus.VALID
    assert first == second

    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime
