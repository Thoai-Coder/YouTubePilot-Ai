
import json

from copy import deepcopy

import pytest

from engines.assessment_input import (
    AssessmentInputBuilder,
)

from engines.verification_checkpoint import (
    CheckpointInspector,
)

from engines.verification_assessment_input_validator import (
    AssessmentInputCheckpointValidator,
)

from engines.verification_checkpoint_validator import (
    StaleCheckpointError,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
)

from tests.test_assessment_input import make_report


RID = "a" * 32


@pytest.fixture
def validator(tmp_path):

    return AssessmentInputCheckpointValidator(
        inspector=CheckpointInspector(
            storage_dir=tmp_path,
        ),
        batch_size=5,
    )


@pytest.fixture
def quality():

    return make_report()


@pytest.fixture
def payload(quality):

    return AssessmentInputBuilder().build_payload(
        deepcopy(quality)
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


def mock_quality_dependency(
    validator,
    monkeypatch,
    quality,
    status=CheckpointStatus.VALID,
):

    write_checkpoint(
        validator,
        PipelineStage.SOURCE_QUALITY,
        quality,
    )

    checkpoint = validator.inspector.inspect_checkpoint(
        RID,
        PipelineStage.SOURCE_QUALITY,
        1,
    )

    checkpoint = validator.update_status(
        checkpoint,
        status,
        "Mock quality dependency",
    )

    monkeypatch.setattr(
        validator,
        "validate_source_quality",
        lambda research_id, batch_id: checkpoint,
    )


def test_valid_payload(validator, payload):

    validator.validate_assessment_input_payload(
        payload
    )


def test_valid_dependency(
    validator,
    payload,
    quality,
):

    validator.validate_assessment_input_dependency(
        payload,
        quality,
    )


def test_no_input_mutation(
    validator,
    payload,
    quality,
):

    before_payload = deepcopy(payload)
    before_quality = deepcopy(quality)

    validator.validate_assessment_input_payload(
        payload
    )

    validator.validate_assessment_input_dependency(
        payload,
        quality,
    )

    assert payload == before_payload
    assert quality == before_quality


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", "2.0"),
        ("research_id", "invalid"),
        ("batch_id", True),
        ("batch_id", 0),
        ("topic", ""),
        ("source_id_scope", "global"),
        ("evidence_origin", "verified_documents"),
        ("independent_verification", True),
        ("independent_verification", 0),
        ("claims", []),
        ("sources", []),
    ],
)
def test_invalid_input_fields(
    validator,
    payload,
    field,
    value,
):

    payload[field] = value

    with pytest.raises(ValueError):

        validator.validate_assessment_input_payload(
            payload
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", True),
        ("id", -1),
        ("title", 123),
        ("domain", None),
        ("domain_origin", "invalid"),
        ("category", ""),
        ("review_priority", "invalid"),
        ("flags", "invalid"),
        ("flags", ["duplicate", "duplicate"]),
        ("content_verified", True),
        ("content_verified", 0),
        ("destination_verified", True),
        ("peer_review_verified", True),
    ],
)
def test_invalid_source_fields(
    validator,
    payload,
    field,
    value,
):

    payload["sources"][0][field] = value

    with pytest.raises(ValueError):

        validator.validate_assessment_input_payload(
            payload
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("claim_id", True),
        ("claim_id", 0),
        ("text", ""),
        ("category", "invalid"),
        ("priority", "invalid"),
        ("status", "supported"),
        ("evidence_status", "missing"),
        ("evidence_text", ""),
        ("source_ids", []),
        ("source_ids", [999]),
        ("source_ids", [0, 0]),
        ("supports", []),
    ],
)
def test_invalid_claim_fields(
    validator,
    payload,
    field,
    value,
):

    payload["claims"][0][field] = value

    with pytest.raises(ValueError):

        validator.validate_assessment_input_payload(
            payload
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("text", ""),
        ("source_ids", []),
        ("source_ids", [999]),
        ("source_ids", [0, 0]),
        ("source_ids", [True]),
    ],
)
def test_invalid_support_fields(
    validator,
    payload,
    field,
    value,
):

    payload["claims"][0]["supports"][0][
        field
    ] = value

    with pytest.raises(ValueError):

        validator.validate_assessment_input_payload(
            payload
        )


def test_duplicate_source(
    validator,
    payload,
):

    payload["sources"].append(
        deepcopy(payload["sources"][0])
    )

    with pytest.raises(ValueError):

        validator.validate_assessment_input_payload(
            payload
        )


def test_duplicate_claim(
    validator,
    payload,
):

    payload["claims"].append(
        deepcopy(payload["claims"][0])
    )

    with pytest.raises(ValueError):

        validator.validate_assessment_input_payload(
            payload
        )


def test_unused_source(
    validator,
    payload,
):

    source = deepcopy(
        payload["sources"][0]
    )

    source["id"] = 1

    payload["sources"].append(source)

    with pytest.raises(ValueError):

        validator.validate_assessment_input_payload(
            payload
        )


def test_incomplete_support_coverage(
    validator,
    payload,
):

    source = deepcopy(
        payload["sources"][0]
    )

    source["id"] = 1

    payload["sources"].append(source)

    payload["claims"][0]["source_ids"].append(1)

    with pytest.raises(ValueError):

        validator.validate_assessment_input_payload(
            payload
        )


def test_unexpected_url(
    validator,
    payload,
):

    payload["sources"][0]["url"] = (
        "https://example.com"
    )

    with pytest.raises(ValueError):

        validator.validate_assessment_input_payload(
            payload
        )


def test_unexpected_support_offset(
    validator,
    payload,
):

    payload["claims"][0]["supports"][0][
        "start_index"
    ] = 0

    with pytest.raises(ValueError):

        validator.validate_assessment_input_payload(
            payload
        )


def test_missing_required_field(
    validator,
    payload,
):

    del payload["evidence_origin"]

    with pytest.raises(ValueError):

        validator.validate_assessment_input_payload(
            payload
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("research_id", "b" * 32),
        ("batch_id", 2),
        ("topic", "Changed topic"),
    ],
)
def test_stale_identity(
    validator,
    payload,
    quality,
    field,
    value,
):

    payload[field] = value

    with pytest.raises(StaleCheckpointError):

        validator.validate_assessment_input_dependency(
            payload,
            quality,
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("text", "Changed claim"),
        ("evidence_text", "Changed evidence"),
        ("priority", "low"),
    ],
)
def test_stale_claim_content(
    validator,
    payload,
    quality,
    field,
    value,
):

    payload["claims"][0][field] = value

    validator.validate_assessment_input_payload(
        payload
    )

    with pytest.raises(StaleCheckpointError):

        validator.validate_assessment_input_dependency(
            payload,
            quality,
        )


def test_stale_source_metadata(
    validator,
    payload,
    quality,
):

    payload["sources"][0]["flags"] = []

    validator.validate_assessment_input_payload(
        payload
    )

    with pytest.raises(StaleCheckpointError):

        validator.validate_assessment_input_dependency(
            payload,
            quality,
        )


def test_missing_checkpoint(validator):

    result = validator.validate_assessment_input(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.MISSING


def test_missing_dependency(
    validator,
    payload,
):

    write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT_INPUT,
        payload,
    )

    result = validator.validate_assessment_input(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.PRESENT


@pytest.mark.parametrize(
    "status",
    [
        CheckpointStatus.PRESENT,
        CheckpointStatus.INVALID,
        CheckpointStatus.STALE,
    ],
)
def test_dependency_blocking(
    validator,
    monkeypatch,
    payload,
    quality,
    status,
):

    mock_quality_dependency(
        validator,
        monkeypatch,
        quality,
        status,
    )

    write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT_INPUT,
        payload,
    )

    result = validator.validate_assessment_input(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.PRESENT


def test_invalid_checkpoint(
    validator,
    payload,
):

    payload["independent_verification"] = True

    write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT_INPUT,
        payload,
    )

    result = validator.validate_assessment_input(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.INVALID


def test_valid_checkpoint(
    validator,
    monkeypatch,
    payload,
    quality,
):

    mock_quality_dependency(
        validator,
        monkeypatch,
        quality,
    )

    write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT_INPUT,
        payload,
    )

    result = validator.validate_assessment_input(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.VALID


def test_stale_checkpoint(
    validator,
    monkeypatch,
    payload,
    quality,
):

    mock_quality_dependency(
        validator,
        monkeypatch,
        quality,
    )

    payload["claims"][0]["evidence_text"] = (
        "Changed evidence"
    )

    write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT_INPUT,
        payload,
    )

    result = validator.validate_assessment_input(
        RID,
        1,
    )

    assert result.status == CheckpointStatus.STALE


def test_checkpoint_immutability(
    validator,
    monkeypatch,
    payload,
    quality,
):

    mock_quality_dependency(
        validator,
        monkeypatch,
        quality,
    )

    path = write_checkpoint(
        validator,
        PipelineStage.ASSESSMENT_INPUT,
        payload,
    )

    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns

    first = validator.validate_assessment_input(
        RID,
        1,
    )

    second = validator.validate_assessment_input(
        RID,
        1,
    )

    assert first.status == CheckpointStatus.VALID
    assert first == second

    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime

