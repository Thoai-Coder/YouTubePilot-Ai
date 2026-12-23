
from copy import deepcopy
from unittest.mock import Mock

import pytest

from engines.verification_report_engine import (
    VerificationReportEngine,
)


RESEARCH_ID = "a" * 32


@pytest.fixture
def report():

    result = Mock()

    result.research_id = RESEARCH_ID
    result.claims = [1, 2]
    result.sources = [1, 2, 3]

    result.model_dump.return_value = {
        "research_id": RESEARCH_ID,
        "created_at": "2026-12-22T10:00:00Z",
        "topic": "Đại dương",
        "claims": [1, 2],
        "sources": [1, 2, 3],
        "publication_approved": False,
    }

    return result


@pytest.fixture
def dependencies(tmp_path, report):

    builder = Mock()
    store = Mock()

    path = tmp_path / f"{RESEARCH_ID}.json"

    builder.build_report.return_value = report

    store.get_output_path.return_value = path
    store.load_report.return_value = report
    store.save_report.return_value = path

    engine = VerificationReportEngine(
        builder=builder,
        store=store,
    )

    return engine, builder, store, path


def test_comparable_payload(report):

    data = (
        VerificationReportEngine
        .comparable_payload(report)
    )

    assert "created_at" not in data

    assert data["research_id"] == RESEARCH_ID


def test_consistent_reports(
    dependencies,
    report,
):

    engine, _, _, _ = dependencies

    engine.validate_consistency(
        report,
        report,
    )


def test_timestamp_difference_allowed(
    dependencies,
    report,
):

    engine, _, _, _ = dependencies

    current = deepcopy(report)

    current.model_dump.return_value[
        "created_at"
    ] = "2026-12-22T11:00:00Z"

    engine.validate_consistency(
        report,
        current,
    )


def test_report_content_unchanged(
    dependencies,
    report,
):

    engine, _, _, _ = dependencies

    original = deepcopy(
        report.model_dump.return_value
    )

    engine.validate_consistency(
        report,
        report,
    )

    assert report.model_dump.return_value == (
        original
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("topic", "Modified topic"),
        ("claims", [1]),
        ("sources", [1]),
        ("publication_approved", True),
        ("checkpoint_sha256", "modified"),
    ],
)
def test_changed_report_rejected(
    dependencies,
    report,
    field,
    value,
):

    engine, _, _, _ = dependencies

    current = deepcopy(report)

    current.model_dump.return_value[
        field
    ] = value

    with pytest.raises(
        ValueError,
        match="does not match current checkpoints",
    ):

        engine.validate_consistency(
            report,
            current,
        )


def test_identity_mismatch(
    dependencies,
    report,
):

    engine, _, _, _ = dependencies

    current = deepcopy(report)
    current.research_id = "b" * 32

    with pytest.raises(
        ValueError,
        match="research identity mismatch",
    ):

        engine.validate_consistency(
            report,
            current,
        )


def test_create_new_report(
    dependencies,
    report,
):

    engine, builder, store, _ = dependencies

    result = engine.run(RESEARCH_ID)

    assert result is report

    builder.build_report.assert_called_once_with(
        RESEARCH_ID
    )

    store.save_report.assert_called_once_with(
        report
    )

    store.load_report.assert_called_once_with(
        RESEARCH_ID
    )


def test_reuse_existing_report(
    dependencies,
    report,
):

    engine, builder, store, path = dependencies

    path.touch()

    result = engine.run(RESEARCH_ID)

    assert result is report

    store.load_report.assert_called_once_with(
        RESEARCH_ID
    )

    builder.build_report.assert_called_once_with(
        RESEARCH_ID
    )

    store.save_report.assert_not_called()


def test_invalid_existing_report_not_overwritten(
    dependencies,
):

    engine, builder, store, path = dependencies

    path.touch()

    store.load_report.side_effect = ValueError(
        "SHA256 mismatch"
    )

    with pytest.raises(
        ValueError,
        match="SHA256 mismatch",
    ):

        engine.run(RESEARCH_ID)

    builder.build_report.assert_not_called()
    store.save_report.assert_not_called()


def test_stale_report_not_overwritten(
    dependencies,
    report,
):

    engine, builder, store, path = dependencies

    path.touch()

    current = deepcopy(report)

    current.model_dump.return_value[
        "topic"
    ] = "Changed"

    builder.build_report.return_value = current

    with pytest.raises(
        ValueError,
        match="does not match current checkpoints",
    ):

        engine.run(RESEARCH_ID)

    store.save_report.assert_not_called()


def test_builder_failure(
    dependencies,
):

    engine, builder, store, _ = dependencies

    builder.build_report.side_effect = ValueError(
        "Invalid checkpoint"
    )

    with pytest.raises(
        ValueError,
        match="Invalid checkpoint",
    ):

        engine.run(RESEARCH_ID)

    store.save_report.assert_not_called()


def test_built_identity_mismatch(
    dependencies,
    report,
):

    engine, builder, store, _ = dependencies

    report.research_id = "b" * 32

    with pytest.raises(
        ValueError,
        match="Built report research ID mismatch",
    ):

        engine.run(RESEARCH_ID)

    store.save_report.assert_not_called()


def test_concurrent_creation(
    dependencies,
    report,
):

    engine, builder, store, _ = dependencies

    store.save_report.side_effect = (
        FileExistsError()
    )

    result = engine.run(RESEARCH_ID)

    assert result is report

    assert builder.build_report.call_count == 2

    store.load_report.assert_called_once_with(
        RESEARCH_ID
    )


def test_roundtrip_mismatch(
    dependencies,
    report,
):

    engine, builder, store, _ = dependencies

    store.load_report.return_value = (
        deepcopy(report)
    )

    with pytest.raises(
        ValueError,
        match="roundtrip mismatch",
    ):

        engine.run(RESEARCH_ID)


def test_save_failure(
    dependencies,
):

    engine, builder, store, _ = dependencies

    store.save_report.side_effect = OSError(
        "Disk error"
    )

    with pytest.raises(
        OSError,
        match="Disk error",
    ):

        engine.run(RESEARCH_ID)

    store.load_report.assert_not_called()
