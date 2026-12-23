import hashlib
import json

from unittest.mock import Mock

import pytest

from config.settings import settings

from engines.verification_checkpoint import (
    CheckpointInspector,
)

from engines.verification_checkpoint_validator import (
    StaleCheckpointError,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    StageCheckpoint,
)

from engines.verification_report_validator import (
    ReportCheckpointValidator,
)


RESEARCH_ID = "a" * 32


@pytest.fixture
def validator(tmp_path, monkeypatch):

    monkeypatch.setattr(
        type(settings),
        "storage_dir",
        property(lambda self: tmp_path),
    )

    inspector = CheckpointInspector(
        storage_dir=tmp_path
    )

    return ReportCheckpointValidator(
        inspector=inspector,
        batch_size=5,
    )


def write_checkpoint(
    validator,
    stage,
    payload,
    batch_id=None,
):

    path = validator.inspector.get_checkpoint_path(
        RESEARCH_ID,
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


def make_checkpoint(
    validator,
    stage,
    status,
    batch_id=None,
):

    path = validator.inspector.get_checkpoint_path(
        RESEARCH_ID,
        stage,
        batch_id,
    )

    digest = None

    if status == CheckpointStatus.VALID:

        payload = {
            "research_id": RESEARCH_ID,
        }

        if batch_id is not None:
            payload["batch_id"] = batch_id

        path = write_checkpoint(
            validator,
            stage,
            payload,
            batch_id,
        )

        digest = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()

    return StageCheckpoint(
        stage=stage,
        batch_id=batch_id,
        path=str(path),
        status=status,
        sha256=digest,
        reason="Test checkpoint",
    )


@pytest.fixture
def prepared(validator, monkeypatch):

    path = write_checkpoint(
        validator,
        PipelineStage.REPORT,
        {
            "report": {
                "research_id": RESEARCH_ID,
            },
        },
    )

    saved = Mock()

    saved.research_id = RESEARCH_ID

    saved.batches = [
        Mock(batch_id=1),
        Mock(batch_id=2),
    ]

    normalization = make_checkpoint(
        validator,
        PipelineStage.NORMALIZATION,
        CheckpointStatus.VALID,
    )

    assessments = {
        batch_id: make_checkpoint(
            validator,
            PipelineStage.ASSESSMENT,
            CheckpointStatus.VALID,
            batch_id,
        )
        for batch_id in (1, 2)
    }

    monkeypatch.setattr(
        validator,
        "validate_report_payload",
        Mock(return_value=saved),
    )

    monkeypatch.setattr(
        validator,
        "validate_normalization",
        Mock(return_value=normalization),
    )

    monkeypatch.setattr(
        validator,
        "build_expected_batches",
        Mock(
            return_value=[
                Mock(batch_id=1),
                Mock(batch_id=2),
            ]
        ),
    )

    monkeypatch.setattr(
        validator,
        "validate_assessment",
        Mock(
            side_effect=lambda rid, bid: (
                assessments[bid]
            )
        ),
    )

    monkeypatch.setattr(
        validator.report_builder,
        "build_report",
        Mock(return_value=saved),
    )

    monkeypatch.setattr(
        validator.report_engine,
        "validate_consistency",
        Mock(),
    )

    return validator, path, saved


def test_missing_report(validator):

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.MISSING
    )


def test_invalid_json(validator):

    path = write_checkpoint(
        validator,
        PipelineStage.REPORT,
        {},
    )

    path.write_text(
        "{invalid json",
        encoding="utf-8",
    )

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )


def test_invalid_envelope(validator):

    write_checkpoint(
        validator,
        PipelineStage.REPORT,
        {
            "report": {
                "research_id": RESEARCH_ID,
            },
        },
    )

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )


def test_report_identity_mismatch(validator):

    write_checkpoint(
        validator,
        PipelineStage.REPORT,
        {
            "report": {
                "research_id": "b" * 32,
            },
        },
    )

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )


def test_payload_delegates_to_store(
    validator,
    monkeypatch,
):

    payload = {"test": "envelope"}

    expected = Mock()

    validate = Mock(
        return_value=expected
    )

    monkeypatch.setattr(
        validator.report_store,
        "validate_envelope",
        validate,
    )

    result = validator.validate_report_payload(
        payload,
        RESEARCH_ID,
    )

    assert result is expected

    validate.assert_called_once_with(
        payload,
        RESEARCH_ID,
    )


def test_valid_report(prepared):

    validator, _, _ = prepared

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.VALID
    )

    assert result.sha256 is not None

    validator.report_builder.build_report \
        .assert_called_once_with(RESEARCH_ID)

    assert (
        validator.validate_assessment.call_count
        == 2
    )


@pytest.mark.parametrize(
    "status",
    [
        CheckpointStatus.MISSING,
        CheckpointStatus.PRESENT,
        CheckpointStatus.INVALID,
        CheckpointStatus.STALE,
    ],
)
def test_blocked_normalization(
    prepared,
    status,
):

    validator, _, _ = prepared

    validator.validate_normalization.return_value = (
        make_checkpoint(
            validator,
            PipelineStage.NORMALIZATION,
            status,
        )
    )

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.PRESENT
    )

    validator.validate_assessment.assert_not_called()

    validator.report_builder.build_report \
        .assert_not_called()


@pytest.mark.parametrize(
    "status",
    [
        CheckpointStatus.MISSING,
        CheckpointStatus.PRESENT,
        CheckpointStatus.INVALID,
        CheckpointStatus.STALE,
    ],
)
def test_blocked_assessment(
    prepared,
    status,
):

    validator, _, _ = prepared

    validator.validate_assessment.side_effect = None

    validator.validate_assessment.return_value = (
        make_checkpoint(
            validator,
            PipelineStage.ASSESSMENT,
            status,
            1,
        )
    )

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.PRESENT
    )

    validator.report_builder.build_report \
        .assert_not_called()


@pytest.mark.parametrize(
    "batch_ids",
    [
        [1],
        [1, 2, 3],
        [3, 4],
    ],
)
def test_report_batch_coverage(
    prepared,
    batch_ids,
):

    validator, _, saved = prepared

    saved.batches = [
        Mock(batch_id=batch_id)
        for batch_id in batch_ids
    ]

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.STALE
    )

    validator.report_builder.build_report \
        .assert_not_called()


def test_unexpected_batch_checkpoint(prepared):

    validator, _, _ = prepared

    write_checkpoint(
        validator,
        PipelineStage.EVIDENCE,
        {
            "research_id": RESEARCH_ID,
            "batch_id": 3,
        },
        3,
    )

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.STALE
    )

    assert "Unexpected batch" in result.reason


def test_invalid_payload(prepared):

    validator, _, _ = prepared

    validator.validate_report_payload.side_effect = (
        ValueError("SHA256 mismatch")
    )

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )

    validator.validate_normalization.assert_not_called()


def test_inconsistent_report(prepared):

    validator, _, _ = prepared

    validator.report_engine.validate_consistency \
        .side_effect = ValueError(
            "Report content mismatch"
        )

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.STALE
    )


def test_dependency_error_conversion(prepared):

    validator, _, saved = prepared

    validator.report_engine.validate_consistency \
        .side_effect = ValueError(
            "Consistency mismatch"
        )

    with pytest.raises(
        StaleCheckpointError,
        match="Consistency mismatch",
    ):

        validator.validate_report_dependency(
            saved,
            saved,
        )


@pytest.mark.parametrize(
    "error",
    [
        ValueError("Invalid dependency"),
        OSError("Read failed"),
        TypeError("Invalid type"),
        KeyError("Missing field"),
    ],
)
def test_builder_failure(prepared, error):

    validator, _, _ = prepared

    validator.report_builder.build_report \
        .side_effect = error

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )


def test_storage_root_mismatch(
    prepared,
    monkeypatch,
    tmp_path,
):

    validator, _, _ = prepared

    monkeypatch.setattr(
        type(settings),
        "storage_dir",
        property(
            lambda self: tmp_path / "other"
        ),
    )

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )

    assert "storage root" in result.reason

    validator.report_builder.build_report \
        .assert_not_called()


def test_report_changed_during_validation(
    prepared,
):

    validator, path, saved = prepared

    def rebuild(research_id):

        path.write_text(
            '{"changed": true}',
            encoding="utf-8",
        )

        return saved

    validator.report_builder.build_report \
        .side_effect = rebuild

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.STALE
    )


def test_dependency_changed_during_validation(
    prepared,
):

    validator, _, saved = prepared

    path = validator.inspector.get_checkpoint_path(
        RESEARCH_ID,
        PipelineStage.ASSESSMENT,
        1,
    )

    def rebuild(research_id):

        path.write_text(
            '{"changed": true}',
            encoding="utf-8",
        )

        return saved

    validator.report_builder.build_report \
        .side_effect = rebuild

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.STALE
    )


def test_report_immutable(prepared):

    validator, path, _ = prepared

    original = path.read_bytes()
    original_mtime = path.stat().st_mtime_ns

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.VALID
    )

    assert path.read_bytes() == original

    assert (
        path.stat().st_mtime_ns
        == original_mtime
    )


def test_repeatable_validation(prepared):

    validator, _, _ = prepared

    first = validator.validate_report(
        RESEARCH_ID
    )

    second = validator.validate_report(
        RESEARCH_ID
    )

    assert first == second

    assert second.status == (
        CheckpointStatus.VALID
    )


def test_no_report_write(
    prepared,
    monkeypatch,
):

    validator, _, _ = prepared

    save = Mock(
        side_effect=AssertionError(
            "Unexpected report write"
        )
    )

    monkeypatch.setattr(
        validator.report_store,
        "save_report",
        save,
    )

    result = validator.validate_report(
        RESEARCH_ID
    )

    assert result.status == (
        CheckpointStatus.VALID
    )

    save.assert_not_called()
