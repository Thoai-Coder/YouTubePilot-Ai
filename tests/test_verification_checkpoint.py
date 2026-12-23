
import hashlib
import json

import pytest

from engines.verification_checkpoint import (
    CheckpointInspector,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
)


RESEARCH_ID = "a" * 32


@pytest.fixture
def inspector(tmp_path):

    return CheckpointInspector(
        storage_dir=tmp_path
    )


def write_checkpoint(
    inspector,
    stage,
    batch_id=None,
    payload=None,
):

    path = inspector.get_checkpoint_path(
        RESEARCH_ID,
        stage,
        batch_id,
    )

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if payload is None:

        payload = {
            "research_id": RESEARCH_ID,
        }

        if batch_id is not None:

            payload["batch_id"] = batch_id

        if stage == PipelineStage.REPORT:

            payload = {
                "report": payload,
            }

    path.write_text(
        json.dumps(payload),
        encoding="utf-8",
    )

    return path


@pytest.mark.parametrize(
    "stage,directory",
    [
        (PipelineStage.RESEARCH, "research"),
        (
            PipelineStage.NORMALIZATION,
            "verification/normalized",
        ),
        (
            PipelineStage.REPORT,
            "verification/reports",
        ),
    ],
)
def test_research_paths(
    inspector,
    stage,
    directory,
):

    path = inspector.get_checkpoint_path(
        RESEARCH_ID,
        stage,
    )

    assert path == (
        inspector.storage_dir
        / directory
        / f"{RESEARCH_ID}.json"
    )


@pytest.mark.parametrize(
    "stage,directory",
    [
        (PipelineStage.EVIDENCE, "evidence"),
        (PipelineStage.MAPPING, "mapped"),
        (
            PipelineStage.SOURCE_QUALITY,
            "quality",
        ),
        (
            PipelineStage.ASSESSMENT_INPUT,
            "assessment_input",
        ),
        (PipelineStage.ASSESSMENT, "assessment"),
    ],
)
def test_batch_paths(
    inspector,
    stage,
    directory,
):

    path = inspector.get_checkpoint_path(
        RESEARCH_ID,
        stage,
        2,
    )

    assert path == (
        inspector.verification_dir
        / directory
        / RESEARCH_ID
        / "batch_002.json"
    )


@pytest.mark.parametrize(
    "research_id",
    ["", "../invalid", "a" * 31, "A" * 32],
)
def test_invalid_research_id(
    inspector,
    research_id,
):

    with pytest.raises(ValueError):

        inspector.get_checkpoint_path(
            research_id,
            PipelineStage.RESEARCH,
        )


@pytest.mark.parametrize(
    "batch_id",
    [None, 0, -1, True, "1"],
)
def test_invalid_batch_id(
    inspector,
    batch_id,
):

    with pytest.raises(ValueError):

        inspector.get_checkpoint_path(
            RESEARCH_ID,
            PipelineStage.EVIDENCE,
            batch_id,
        )


def test_research_rejects_batch(inspector):

    with pytest.raises(ValueError):

        inspector.get_checkpoint_path(
            RESEARCH_ID,
            PipelineStage.RESEARCH,
            1,
        )


def test_missing_checkpoint(inspector):

    result = inspector.inspect_checkpoint(
        RESEARCH_ID,
        PipelineStage.RESEARCH,
    )

    assert result.status == (
        CheckpointStatus.MISSING
    )

    assert result.sha256 is None


def test_present_checkpoint(inspector):

    write_checkpoint(
        inspector,
        PipelineStage.RESEARCH,
    )

    result = inspector.inspect_checkpoint(
        RESEARCH_ID,
        PipelineStage.RESEARCH,
    )

    assert result.status == (
        CheckpointStatus.PRESENT
    )

    assert result.sha256 is not None


def test_hash_matches_file(inspector):

    path = write_checkpoint(
        inspector,
        PipelineStage.RESEARCH,
    )

    result = inspector.inspect_checkpoint(
        RESEARCH_ID,
        PipelineStage.RESEARCH,
    )

    expected = hashlib.sha256(
        path.read_bytes()
    ).hexdigest()

    assert result.sha256 == expected


@pytest.mark.parametrize(
    "content",
    [
        "",
        "{",
        "[]",
        "null",
        '{"value": NaN}',
        '{"value": Infinity}',
        '{"value": -Infinity}',
        '{"value": 1, "value": 2}',
    ],
)
def test_invalid_json(
    inspector,
    content,
):

    path = write_checkpoint(
        inspector,
        PipelineStage.RESEARCH,
    )

    path.write_text(
        content,
        encoding="utf-8",
    )

    result = inspector.inspect_checkpoint(
        RESEARCH_ID,
        PipelineStage.RESEARCH,
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )


def test_invalid_utf8(inspector):

    path = write_checkpoint(
        inspector,
        PipelineStage.RESEARCH,
    )

    path.write_bytes(b"\xff\xfe")

    result = inspector.inspect_checkpoint(
        RESEARCH_ID,
        PipelineStage.RESEARCH,
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )


def test_research_identity_mismatch(inspector):

    write_checkpoint(
        inspector,
        PipelineStage.RESEARCH,
        payload={
            "research_id": "b" * 32,
        },
    )

    result = inspector.inspect_checkpoint(
        RESEARCH_ID,
        PipelineStage.RESEARCH,
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )

    assert "research ID mismatch" in result.reason


@pytest.mark.parametrize(
    "actual_batch_id",
    [None, 2, True, "1"],
)
def test_batch_identity_mismatch(
    inspector,
    actual_batch_id,
):

    write_checkpoint(
        inspector,
        PipelineStage.EVIDENCE,
        1,
        payload={
            "research_id": RESEARCH_ID,
            "batch_id": actual_batch_id,
        },
    )

    result = inspector.inspect_checkpoint(
        RESEARCH_ID,
        PipelineStage.EVIDENCE,
        1,
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )


def test_report_envelope(inspector):

    write_checkpoint(
        inspector,
        PipelineStage.REPORT,
    )

    result = inspector.inspect_checkpoint(
        RESEARCH_ID,
        PipelineStage.REPORT,
    )

    assert result.status == (
        CheckpointStatus.PRESENT
    )


def test_invalid_report_envelope(inspector):

    write_checkpoint(
        inspector,
        PipelineStage.REPORT,
        payload={
            "research_id": RESEARCH_ID,
        },
    )

    result = inspector.inspect_checkpoint(
        RESEARCH_ID,
        PipelineStage.REPORT,
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )


def test_directory_checkpoint(inspector):

    path = inspector.get_checkpoint_path(
        RESEARCH_ID,
        PipelineStage.RESEARCH,
    )

    path.mkdir(parents=True)

    result = inspector.inspect_checkpoint(
        RESEARCH_ID,
        PipelineStage.RESEARCH,
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )


def test_symlink_checkpoint(
    inspector,
    tmp_path,
):

    target = tmp_path / "target.json"

    target.write_text(
        "{}",
        encoding="utf-8",
    )

    path = inspector.get_checkpoint_path(
        RESEARCH_ID,
        PipelineStage.RESEARCH,
    )

    path.parent.mkdir(parents=True)

    path.symlink_to(target)

    result = inspector.inspect_checkpoint(
        RESEARCH_ID,
        PipelineStage.RESEARCH,
    )

    assert result.status == (
        CheckpointStatus.INVALID
    )


def test_empty_batch_discovery(inspector):

    assert inspector.discover_batch_ids(
        RESEARCH_ID,
        PipelineStage.EVIDENCE,
    ) == []


def test_batch_discovery_sorted(inspector):

    for batch_id in [3, 1, 2]:

        write_checkpoint(
            inspector,
            PipelineStage.EVIDENCE,
            batch_id,
        )

    assert inspector.discover_batch_ids(
        RESEARCH_ID,
        PipelineStage.EVIDENCE,
    ) == [1, 2, 3]


@pytest.mark.parametrize(
    "filename",
    [
        "batch_1.json",
        "batch_000.json",
        "batch_0001.json",
        "batch_invalid.json",
    ],
)
def test_invalid_batch_filename(
    inspector,
    filename,
):

    path = inspector.get_checkpoint_path(
        RESEARCH_ID,
        PipelineStage.EVIDENCE,
        1,
    )

    path.parent.mkdir(parents=True)

    (
        path.parent / filename
    ).write_text("{}")

    with pytest.raises(ValueError):

        inspector.discover_batch_ids(
            RESEARCH_ID,
            PipelineStage.EVIDENCE,
        )


def test_discover_all_batch_ids(inspector):

    write_checkpoint(
        inspector,
        PipelineStage.EVIDENCE,
        1,
    )

    write_checkpoint(
        inspector,
        PipelineStage.ASSESSMENT,
        3,
    )

    assert inspector.discover_all_batch_ids(
        RESEARCH_ID
    ) == [1, 3]


def test_empty_research_inspection(inspector):

    results = inspector.inspect_research(
        RESEARCH_ID
    )

    assert len(results) == 3

    assert all(
        item.status == CheckpointStatus.MISSING
        for item in results
    )


def test_partial_batch_inspection(inspector):

    write_checkpoint(
        inspector,
        PipelineStage.EVIDENCE,
        1,
    )

    results = inspector.inspect_research(
        RESEARCH_ID
    )

    assert len(results) == 8

    assert sum(
        item.status == CheckpointStatus.PRESENT
        for item in results
    ) == 1

    assert sum(
        item.status == CheckpointStatus.MISSING
        for item in results
    ) == 7


def test_inspection_does_not_modify_file(
    inspector,
):

    path = write_checkpoint(
        inspector,
        PipelineStage.RESEARCH,
    )

    original = path.read_bytes()
    mtime = path.stat().st_mtime_ns

    inspector.inspect_research(
        RESEARCH_ID
    )

    assert path.read_bytes() == original

    assert path.stat().st_mtime_ns == mtime
